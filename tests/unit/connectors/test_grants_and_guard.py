# SPDX-License-Identifier: Apache-2.0
"""Read-only check (MySQL SHOW GRANTS) and the personal-column guard on every source query."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from othor.connectors.sql.grants import REFUSED, mysql_write_privileges
from othor.connectors.sql.query_log import (
    PersonalColumnInQuery,
    QueryLog,
    guard_sql,
    personal_map,
)
from othor.connectors.sql.scan import stats_sql

RO = [
    "GRANT USAGE ON *.* TO `othor_ro`@`%`",
    "GRANT SELECT, SHOW VIEW ON `erp_db`.* TO `othor_ro`@`%`",
]


def test_refusal_message_is_verbatim():
    assert REFUSED == "This user can change data. Create a read-only user and try again."


def test_read_only_mysql_user_passes():
    assert mysql_write_privileges(RO, "erp_db") == []


@pytest.mark.parametrize(
    ("line", "bad"),
    [
        (
            "GRANT SELECT, INSERT, UPDATE, DELETE ON `erp_db`.* TO `othor_rw`@`%`",
            ["DELETE", "INSERT", "UPDATE"],
        ),
        (
            "GRANT ALL PRIVILEGES ON *.* TO `root`@`%` WITH GRANT OPTION",
            ["ALL PRIVILEGES", "GRANT OPTION"],
        ),
        ("GRANT ALL PRIVILEGES ON `erp_db`.* TO `x`@`%`", ["ALL PRIVILEGES"]),
        ("GRANT SELECT, CREATE, DROP ON `erp_db`.* TO `x`@`%`", ["CREATE", "DROP"]),
        ("GRANT UPDATE (`status`) ON `erp_db`.`invoices` TO `x`@`%`", ["UPDATE"]),
        ("GRANT INSERT ON *.* TO `x`@`%`", ["INSERT"]),
        ("GRANT `writer_role`@`%` TO `x`@`%`", ["ROLE writer_role"]),
    ],
)
def test_writer_mysql_user_is_refused(line, bad):
    assert sorted(mysql_write_privileges([*RO, line], "erp_db")) == sorted(bad)


def test_rights_on_another_database_do_not_count():
    other = "GRANT INSERT, UPDATE ON `scratch`.* TO `othor_ro`@`%`"
    assert mysql_write_privileges([*RO, other], "erp_db") == []


# #242 (an outside report, 2 Dec 2026): names MySQL writes other than plainly. The reporter's
# own cases, plus their two controls (the second is the test above).
@pytest.mark.parametrize(
    ("line", "database", "bad"),
    [
        ("GRANT INSERT ON `my\\_shop`.* TO `u`@`%`", "my_shop", ["INSERT"]),
        ("GRANT INSERT ON `shop%`.* TO `u`@`%`", "shop", ["INSERT"]),
        ("GRANT INSERT ON `other%`.* TO `u`@`%`", "shop", []),
        ("GRANT INSERT ON `my shop`.* TO `u`@`%`", "my shop", ["INSERT"]),
        ("GRANT INSERT ON `a.b`.* TO `u`@`%`", "a.b", ["INSERT"]),
        ("GRANT INSERT ON `erp_db`.* TO `u`@`%`", "erp_db", ["INSERT"]),
        # `_` is one character on a database-level grant, and an escaped one is only itself
        ("GRANT INSERT ON `erp_db`.* TO `u`@`%`", "erpXdb", ["INSERT"]),
        ("GRANT INSERT ON `erp\\_db`.* TO `u`@`%`", "erpXdb", []),
        # on a table the name is literal
        ("GRANT UPDATE ON `erp%`.`invoices` TO `u`@`%`", "erp_db", []),
        ("GRANT UPDATE ON `erp\\_db`.`invoices` TO `u`@`%`", "erp_db", ["UPDATE"]),
        ("GRANT UPDATE ON `ERP_DB`.`invoices` TO `u`@`%`", "erp_db", ["UPDATE"]),
        ("GRANT INSERT ON `we``ird`.* TO `u`@`%`", "we`ird", ["INSERT"]),
        # a column list with several columns is one right; reading some columns stays read-only
        ("GRANT UPDATE (`a`, `b`) ON `erp_db`.`t` TO `u`@`%`", "erp_db", ["UPDATE"]),
        ("GRANT SELECT (`a`, `b`) ON `erp_db`.`t` TO `u`@`%`", "erp_db", []),
        ("GRANT EXECUTE ON PROCEDURE `erp_db`.`p` TO `u`@`%`", "erp_db", []),
        ("GRANT PROXY ON ``@`` TO `u`@`%`", "erp_db", []),
        # a GRANT line we can't read counts as a write
        ("GRANT INSERT ON `unclosed.* TO `u`@`%`", "erp_db", ["UNREADABLE GRANT"]),
    ],
)
def test_mysql_names_are_read_as_mysql_reads_them(line, database, bad):
    assert mysql_write_privileges([line], database) == bad


PERSONAL = {
    "employee": {"name", "phone", "email", "pan", "bank_account", "address"},
    "customers": {"contact_email", "contact_phone"},
}


def test_guard_blocks_a_personal_column():
    with pytest.raises(PersonalColumnInQuery):
        guard_sql('SELECT count("pan") FROM "public"."employee"', PERSONAL)
    with pytest.raises(PersonalColumnInQuery):
        guard_sql("SELECT contact_email FROM erp_db.customers", PERSONAL)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM public.employee",
        'SELECT e.* FROM "public"."employee" e',
        'SELECT DISTINCT * FROM "public"."employee"',
        "SELECT plant, employee.* FROM public.employee",
        "SELECT count(*) FROM (SELECT * FROM public.employee) s",
        "SELECT `e`.* FROM `erp_db`.`customers` `e`",
    ],
)
def test_guard_blocks_every_column_at_once(sql):
    """0.61.17: a star reads the personal columns too, though it names none of them."""
    with pytest.raises(PersonalColumnInQuery):
        guard_sql(sql, PERSONAL)


def test_guard_allows_a_count_a_product_and_a_star_elsewhere():
    guard_sql('SELECT count(*), sum("rate" * "hours") FROM "public"."employee"', PERSONAL)
    guard_sql('SELECT sum("e"."rate"*2), count( * ) FROM "public"."employee" "e"', PERSONAL)
    guard_sql("SELECT plant FROM public.employee WHERE plant <> 'a, * b.*'", PERSONAL)
    guard_sql("SELECT * FROM public.plants", PERSONAL)  # no personal column in it


def test_two_schemas_with_a_table_of_one_name_keep_their_own_lists():
    def t(schema, cols, source="s1"):
        return SimpleNamespace(
            schema=schema, name="Customers", personal=cols, source_id=source, duck_table=None
        )

    crm, sales = t("crm", {"email", "name", "phone"}), t("sales", {"contact_email"})
    for tables in ([crm, sales], [sales, crm]):  # whichever comes last
        got = personal_map(tables)
        guard_sql('SELECT "name" FROM "sales"."customers"', got)
        for sql in (
            'SELECT "phone" FROM "crm"."customers"',
            'SELECT "contact_email" FROM "sales"."customers"',
            "SELECT phone FROM customers",  # no schema named: every table of the name
        ):
            with pytest.raises(PersonalColumnInQuery):
                guard_sql(sql, got)
    other = t("crm", {"pan"}, "s2")  # the same schema and name in another source
    assert personal_map([crm, other]) == {("crm", "customers"): {"email", "name", "phone", "pan"}}
    assert personal_map([crm, other], "s2") == {("crm", "customers"): {"pan"}}


def test_guard_allows_non_personal_columns_and_literals():
    guard_sql('SELECT count(*), count(DISTINCT "plant") FROM "public"."employee"', PERSONAL)
    guard_sql("SELECT name, region FROM erp_db.customers", PERSONAL)  # company name, not personal
    guard_sql(
        "SELECT column_name FROM information_schema.columns WHERE column_name = 'pan'", PERSONAL
    )


def test_stats_query_for_employee_never_names_a_personal_column():
    cols = [
        ("employee_id", "int"),
        ("department", "text"),
        ("plant", "text"),
        ("grade", "text"),
        ("join_date", "date"),
        ("exit_date", "date"),
    ]
    for dialect in ("postgresql", "mysql"):
        sql = stats_sql(dialect, "public", "employee", cols, sample=False)
        guard_sql(sql, PERSONAL)
        for p in PERSONAL["employee"]:
            assert f'"{p}"' not in sql and f"`{p}`" not in sql


def test_query_log_records_hash_and_rows():
    log = QueryLog(personal=PERSONAL)
    log.record("SELECT 1", {}, rows=1, ms=2)
    (q,) = log.entries
    assert q.rows == 1 and len(q.hash) == 64
