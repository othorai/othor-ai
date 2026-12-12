# SPDX-License-Identifier: Apache-2.0
"""The SAP pack on the page and in the drafting job: a recognised Business One source is
suggested the plain name "SAP Business One" (the owner saves it; nothing is renamed until they
do, rule 6), and a model's drafts give way to the pack's for the pack's tables."""

from __future__ import annotations

from othor.connectors import naming, service
from othor.connectors.models import SourceTable
from othor.core.crypto import InstanceKey
from othor.core.tenancy import tenant_scope
from othor.setup import drafts
from tests.fixtures import sap_b1


def _source(s, key, cid, tables):
    src = service.create_sql_source(
        s,
        key,
        cid,
        kind="sqlserver",
        config={"host": "db", "port": 1433, "database": "SBODEMOIN", "user": "othor_ro"},
        password="x",
        actor="t",
        in_setup=True,
    )
    s.flush()
    for i, name in enumerate(tables):
        s.add(
            SourceTable(
                source_id=src.id,
                schema="dbo",
                name=name,
                use="metric_source",
                looks_like="Sales invoices · amount, date",
                stable_key=f"k{i}",
                row_count=10,
            )
        )
    s.flush()
    return src


def test_a_business_one_source_is_suggested_its_product_name(
    session_factory, two_companies, tmp_path
):
    cid, _ = two_companies
    key = InstanceKey.load_or_create(tmp_path / "k", allow_create=True)
    with session_factory() as s, tenant_scope(cid):
        src = _source(s, key, cid, sorted(sap_b1.TABLES))
        assert naming.suggest(s, src) == "SAP Business One"
        assert src.display_name is None  # suggested only: the owner saves it
        other = _source(s, key, cid, ["invoices", "customers"])
        assert naming.suggest(s, other) != "SAP Business One"


def test_a_models_drafts_give_way_to_the_pack():
    from othor.jobs.draft_job import _with_sap_pack
    from othor.setup.inputs import SetupInputs

    cat = sap_b1.catalog()
    inp = SetupInputs(cat, [], {}, {}, "")
    by_model = [
        drafts.Draft(
            "net_revenue",
            {"name": "Revenue", "table": {"source": "SBODEMOIN", "schema": "dbo", "table": "INV1"}},
            {},
        ),
        drafts.Draft(
            "oinv_total",
            {"name": "Total", "table": {"source": "SBODEMOIN", "schema": "dbo", "table": "OINV"}},
            {},
        ),
        drafts.Draft("margin", {"name": "Margin", "formula": {"metric": "net_revenue"}}, {}),
    ]
    got = _with_sap_pack(inp, by_model)
    keys = [d.key for d in got]
    assert keys == [*sap_b1.KEYS, "margin"]
    assert got[2].body["name"] == "Net revenue"  # the pack's own
