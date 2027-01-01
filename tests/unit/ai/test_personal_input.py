# SPDX-License-Identifier: Apache-2.0
"""0.61.17: what reaches a model, for every caller. The gateway looks up the company's personal
columns itself and refuses an input, or a conversation, that hands one over; email addresses and
phone numbers in words people typed or uploaded are masked before the call and in its log.
Figures, dates and codes are left as they are."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
import sqlalchemy as sa

from othor.ai.gateway import Attachment, ModelGateway, ProviderReply
from othor.ai.guards import mask_contacts, masked
from othor.ai.models import ModelCall
from othor.connectors.models import Source, SourceColumn, SourceTable
from othor.core.tenancy import tenant_scope


class Seeing:
    name = "fake"
    configured = True

    def __init__(self) -> None:
        self.sent: list[str] = []

    def call(self, system: Any, messages: Any, schema: Any, max_tokens: int = 0) -> ProviderReply:
        self.sent.append(json.dumps(messages, ensure_ascii=False))
        return ProviderReply(json.dumps({"lines": []}), "fake-model", 4, 1)


@pytest.fixture
def world(session_factory: Any, two_companies: Any) -> tuple[Any, uuid.UUID, uuid.UUID, Seeing]:
    a, b = two_companies
    for cid, table, cols in (
        (a, "employee", {"name": True, "mobile_no": True, "plant": False}),
        (a, "product", {"name": False}),  # everyday here, personal there
        (b, "staff", {"pan": True}),
    ):
        with session_factory() as s, tenant_scope(cid):
            src = Source(name=table, kind="postgres", status="connected", config={})
            s.add(src)
            s.flush()
            t = SourceTable(source_id=src.id, schema="public", name=table, stable_key=table)
            s.add(t)
            s.flush()
            for i, (c, p) in enumerate(cols.items()):
                s.add(
                    SourceColumn(table_id=t.id, name=c, data_type="text", kind="text",
                                 position=i, is_personal=p)
                )  # fmt: skip
            s.commit()
    return session_factory, a, b, Seeing()


def _ask(world: Any, inputs: dict[str, Any], cid: Any = None, **kw: Any) -> Any:
    sf, a, _b, p = world
    return ModelGateway(sf, p).complete(cid or a, "brief_rewrite", "v1", inputs, **kw)


def test_a_personal_column_is_refused_for_every_caller(world: Any) -> None:
    """Nobody passes the names here: the gateway knows them."""
    for inputs in (
        {"columns": ["plant", "Mobile_No"]},
        {"tables": [{"table": "employee", "columns": [{"column": "mobile_no"}]}]},
    ):
        got = _ask(world, inputs)
        assert not got.ok and got.guard == "refused-input"
    assert world[3].sent == []


def test_everyday_names_and_other_companies_do_not_refuse(world: Any) -> None:
    assert _ask(world, {"columns": ["name", "plant"]}).ok  # a product's name
    assert _ask(world, {"columns": ["pan"]}).ok  # another company's
    assert _ask(world, {"mobile_no": "how the prompt names a field"}).ok
    assert not _ask(world, {"columns": ["pan"]}, cid=world[2]).ok


def test_the_conversation_is_checked_as_the_input_is(world: Any) -> None:
    hist = ({"role": "user", "content": "mobile_no"}, {"role": "assistant", "content": "…"})
    assert _ask(world, {"q": "and?"}, history=hist).guard == "refused-input"
    hist = (
        {"role": "user", "content": "Ask Asha Rao, asha.rao@kaveri.example or 98450 12345 (phone)"},
        {"role": "assistant", "content": "Net revenue rose to ₹9845012345."},
    )
    assert _ask(world, {"q": "and?"}, history=hist).ok
    (sent,) = world[3].sent
    assert "asha.rao" not in sent and "₹9845012345" in sent


def test_contacts_in_a_document_are_masked_in_the_call_and_its_log(world: Any) -> None:
    text = "Net revenue is invoiced less returns. Ask Asha, asha@kaveri.example, +91 98450 12345"
    att = Attachment("pdf", "application/pdf", b"%PDF-1.4", "for asha@kaveri.example.pdf")
    inputs = {"document": [{"page": "p. 1", "text": text}], "filename": att.name}
    assert _ask(world, inputs, attachments=(att,)).ok
    (sent,) = world[3].sent
    assert "Net revenue is invoiced less returns." in sent and "[email]" in sent
    assert "asha@" not in sent and "98450" not in sent
    with world[0]() as s, tenant_scope(world[1]):
        row = s.scalars(sa.select(ModelCall)).one()
        kept = json.dumps(row.input)
    assert "asha@" not in kept and "98450" not in kept
    assert inputs["document"][0]["text"] == text  # the caller's own copy is untouched


@pytest.mark.parametrize(
    ("text", "out"),
    [
        ("mail a.b+c@x-y.co.in now", "mail [email] now"),
        ("+91 98450 12345", "[phone]"),
        ("+919845012345", "[phone]"),
        ("+1 (415) 555-0132 ext", "[phone] ext"),
        ("9845012345", "[phone]"),
        ("Phone: 080 4123 4567", "Phone: [phone]"),
        ("Tel. 022-24151234, Mumbai", "Tel. [phone], Mumbai"),
        ("call 98450-12345", "call [phone]"),
        ("(415) 555-0132", "[phone]"),
    ],
)
def test_contacts(text: str, out: str) -> None:
    assert mask_contacts(text) == out


@pytest.mark.parametrize(
    "text",
    [
        "₹9845012345",
        "Rs 9845012345",
        "98,45,01,23,456",
        "2026-11-01 2026-12-27",
        "FY 2024-25 2025-26 2026-27",
        "12000 13000 14000 15000",
        "65000 72000",
        "invoice 100234567890",
        "GSTIN 29ABCDE1234F1Z5",
        "+12.5% to +14.25%",
        "+1200 300 on 1 Nov",
        "9845012345.50",
        "Contact 14 customers in 30 days",
        "target 1234567890",
        "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed",
        "6f9845012345ab",
    ],
)
def test_figures_dates_and_codes_stay(text: str) -> None:
    assert mask_contacts(text) == text


def test_only_words_are_masked_never_numbers_or_field_names() -> None:
    x = {"a@b.example": [9845012345, "x@y.example", None, {"n": 1.5}]}
    assert masked(x) == {"a@b.example": [9845012345, "[email]", None, {"n": 1.5}]}
