# SPDX-License-Identifier: Apache-2.0
"""0.61.17: the read-only check on PostgreSQL, on a real server (the test metadata server; a
database and logins of its own, dropped at the end). A login that could change data some other
way than a plain table right is refused, and told which; the login our own instructions make, and
ordinary read-only ones, still connect."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import pytest
import sqlalchemy as sa

from othor.connectors.sql.grants import REFUSED, postgres_check, refusal
from tests.conftest import PG_ADMIN_URL, require_services

SCHEMAS = ("public", "sales")


class Server:
    def __init__(self) -> None:
        self.tag = uuid.uuid4().hex[:10]
        self.db = f"othor_rights_{self.tag}"
        self.admin = sa.make_url(PG_ADMIN_URL)
        self.roles: list[str] = []

    def run(self, *sql: str, db: str | None = None) -> None:
        eng = sa.create_engine(self.admin.set(database=db or self.db), isolation_level="AUTOCOMMIT")
        try:
            with eng.connect() as c:
                for q in sql:
                    c.exec_driver_sql(q)
        finally:
            eng.dispose()

    def role(self, what: str, options: str = "NOLOGIN") -> str:
        name = f"r_{self.tag}_{what}"
        self.run(f"CREATE ROLE {name} {options}")
        self.roles.append(name)
        return name

    def login(self, what: str, options: str = "") -> str:
        """As the page's own instructions make one: connect, usage, select."""
        name = self.role(what, f"LOGIN PASSWORD 'x' {options}")
        self.run(
            f"GRANT CONNECT ON DATABASE {self.db} TO {name}",
            f"GRANT USAGE ON SCHEMA public, sales TO {name}",
            f"GRANT SELECT ON ALL TABLES IN SCHEMA public, sales TO {name}",
        )
        return name

    def check(self, user: str, schemas: tuple[str, ...] = SCHEMAS) -> list[str]:
        url = self.admin.set(database=self.db, username=user, password="x")
        eng = sa.create_engine(url, poolclass=sa.pool.NullPool)
        try:
            with eng.connect() as c:
                return postgres_check(c, schemas)
        finally:
            eng.dispose()

    def drop(self) -> None:
        self.run(f"DROP DATABASE IF EXISTS {self.db} WITH (FORCE)", db=self.admin.database)
        for r in reversed(self.roles):
            self.run(f"DROP ROLE IF EXISTS {r}", db=self.admin.database)


@pytest.fixture(scope="module")
def pg() -> Iterator[Server]:
    srv = Server()
    try:
        srv.run(f"CREATE DATABASE {srv.db}", db=srv.admin.database)
    except sa.exc.OperationalError:
        require_services("PostgreSQL (the metadata server)")
    try:
        srv.run(
            "REVOKE CREATE ON SCHEMA public FROM PUBLIC",  # PostgreSQL 14's default gives it
            "CREATE SCHEMA sales",
            "CREATE TABLE sales.invoice (id serial PRIMARY KEY, amount numeric)",
            "CREATE TABLE public.plant (id int PRIMARY KEY, name text)",
        )
        yield srv
    finally:
        srv.drop()


def test_the_login_we_ask_for_connects(pg: Server) -> None:
    assert pg.check(pg.login("plain")) == []


def test_a_login_in_a_read_only_group_connects(pg: Server) -> None:
    """The usual way to give people read access: a group role that only reads; and PostgreSQL's
    own read-everything role."""
    readers = pg.role("readers")
    pg.run(f"GRANT SELECT ON ALL TABLES IN SCHEMA public, sales TO {readers}")
    a = pg.login("in_readers")
    b = pg.login("reads_all")
    pg.run(f"GRANT {readers} TO {a}", f"GRANT pg_read_all_data TO {b}")
    assert pg.check(a) == [] and pg.check(b) == []


@pytest.mark.parametrize("inherit", ["", "NOINHERIT"])
def test_a_login_that_can_become_a_writer_is_refused(pg: Server, inherit: str) -> None:
    n = "ni" if inherit else "in"
    writer = pg.role(f"writer_{n}")
    pg.run(f"GRANT USAGE ON SCHEMA sales TO {writer}", f"GRANT DELETE ON sales.invoice TO {writer}")
    user = pg.login(f"switch_{n}", inherit)
    pg.run(f"GRANT {writer} TO {user}")
    bad = pg.check(user)
    assert f"ROLE {writer}" in bad


def test_a_role_reached_through_another_counts(pg: Server) -> None:
    writer, middle = pg.role("writer_far"), pg.role("middle", "NOLOGIN NOINHERIT")
    user = pg.login("far", "NOINHERIT")
    pg.run(
        f"GRANT UPDATE (amount) ON sales.invoice TO {writer}",
        f"GRANT {writer} TO {middle}",
        f"GRANT {middle} TO {user}",
    )
    assert f"ROLE {writer}" in pg.check(user)


@pytest.mark.parametrize("option", ["CREATEROLE", "CREATEDB", "BYPASSRLS"])
def test_a_role_that_can_change_the_server_counts(pg: Server, option: str) -> None:
    boss = pg.role(f"boss_{option.lower()}", f"NOLOGIN {option}")
    user = pg.login(f"to_{option.lower()}")
    pg.run(f"GRANT {boss} TO {user}")
    assert f"ROLE {boss}" in pg.check(user)


@pytest.mark.parametrize("server", ["pg_write_server_files", "pg_execute_server_program"])
def test_rights_on_the_servers_files_and_programs_are_refused(pg: Server, server: str) -> None:
    user = pg.login(server[3:12])
    pg.run(f"GRANT {server} TO {user}")
    assert pg.check(user) == [f"SERVER {server}"]


@pytest.mark.parametrize("right", ["UPDATE", "USAGE"])
def test_a_right_to_move_a_sequence_is_refused(pg: Server, right: str) -> None:
    user = pg.login(f"seq_{right.lower()}")
    pg.run(f"GRANT {right} ON SEQUENCE sales.invoice_id_seq TO {user}")
    assert pg.check(user) == ["SEQUENCE sales.invoice_id_seq"]


def test_reading_a_sequence_is_reading(pg: Server) -> None:
    user = pg.login("seq_select")
    pg.run(f"GRANT SELECT ON ALL SEQUENCES IN SCHEMA sales TO {user}")
    assert pg.check(user) == []


def _function(pg: Server, name: str, body: str, how: str = "SECURITY DEFINER") -> None:
    pg.run(
        f"CREATE FUNCTION sales.{name}() RETURNS void LANGUAGE plpgsql {how} "
        f"AS $$ BEGIN {body} END $$",
        f"REVOKE EXECUTE ON FUNCTION sales.{name}() FROM PUBLIC",
    )


@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("purge", "DELETE FROM sales.invoice;"),
        ("fix", "update sales.invoice set amount = 0;"),
        ("dyn", "EXECUTE 'something';"),
    ],
)
def test_a_function_that_writes_with_its_owners_rights_is_refused(
    pg: Server, name: str, body: str
) -> None:
    _function(pg, name, body)
    user = pg.login(f"fn_{name}")
    assert pg.check(user) == []  # not theirs to run
    pg.run(f"GRANT EXECUTE ON FUNCTION sales.{name}() TO {user}")
    assert pg.check(user) == [f"FUNCTION sales.{name}"]


def test_functions_that_change_nothing_do_not_lock_anyone_out(pg: Server) -> None:
    """One that only reads; one that writes with the caller's own rights (so it can't, for a
    read-only login)."""
    _function(pg, "count_them", "PERFORM count(*) FROM sales.invoice; /* never: delete */")
    _function(pg, "as_caller", "DELETE FROM sales.invoice;", how="SECURITY INVOKER")
    user = pg.login("fn_ok")
    pg.run(f"GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA sales TO {user}")
    pg.run(
        *(f"REVOKE EXECUTE ON FUNCTION sales.{n}() FROM {user}" for n in ("purge", "fix", "dyn"))
    )
    assert pg.check(user) == []


def test_the_message_says_what_was_found() -> None:
    assert refusal(["WRITE ON sales.invoice"]) == REFUSED
    said = refusal(["ROLE app_writer", "SEQUENCE sales.invoice_id_seq"])
    assert said.startswith(REFUSED)
    assert "It can switch to the role app_writer, which can change data." in said
    assert "It can change the sequence sales.invoice_id_seq." in said
    assert "It can run sales.purge, which changes data." in refusal(["FUNCTION sales.purge"])
    assert "files or programs on the database server" in refusal(["SERVER pg_write_server_files"])
    # a long list stays short
    many = refusal([f"FUNCTION sales.f{i}" for i in range(9)])
    assert many.count("It can run") == 2
