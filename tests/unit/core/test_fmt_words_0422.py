# SPDX-License-Identifier: Apache-2.0
"""0.42.2 (#185, #187): one English singular and one possessive for names inside sentences."""

import pytest

from othor.core import fmt


@pytest.mark.parametrize(
    ("plural", "one"),
    [
        ("policies", "policy"),
        ("entries", "entry"),
        ("categories", "category"),
        ("invoices", "invoice"),
        ("collections", "collection"),
        ("addresses", "address"),
        ("boxes", "box"),
        ("branches", "branch"),
        ("status", "status"),
        ("sales", "sale"),
        ("series", "series"),
        ("data", "data"),
        ("Policies", "Policy"),
        ("match", "match"),
    ],
)
def test_singular(plural: str, one: str) -> None:
    assert fmt.singular(plural) == one


@pytest.mark.parametrize(
    ("name", "said"),
    [
        ("Ravira Exports", "Ravira Exports’"),
        ("Surat", "Surat’s"),
        ("BOS", "BOS’s"),
        ("West", "West’s"),
        ("Sales", "Sales’"),
    ],
)
def test_possessive(name: str, said: str) -> None:
    assert fmt.possessive(name) == said


@pytest.mark.parametrize(
    ("one", "many"),
    [
        ("policy", "policies"),
        ("invoice", "invoices"),
        ("day", "days"),
        ("box", "boxes"),
        ("batch", "batches"),
    ],
)
def test_plural(one: str, many: str) -> None:
    assert fmt.plural(one) == many
