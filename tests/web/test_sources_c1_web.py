# SPDX-License-Identifier: Apache-2.0
"""Connectors Set 1 (C1, 1 Dec 2026): the connect panels of SQL Server, Oracle, Snowflake,
BigQuery, Redshift and ClickHouse render with their own read-only steps and fields, check what's
missing in plain words, keep keys encrypted and out of the page, and show a write-capable login's
refusal. The database itself is not reached: the test connection's answer is recorded."""

from __future__ import annotations

import json
import re
import uuid

import pytest

from othor.connectors import credentials
from othor.connectors.models import Source
from othor.connectors.sql.grants import REFUSED
from othor.connectors.sql.scan import ConnectionCheck
from othor.core.tenancy import system_scope
from tests.web.conftest import Env
from tests.web.test_sources_web import _db, _host, _jobs, _post, _to_sources

PANELS = {
    "sqlserver": (
        "Connect SQL Server",
        "ALTER ROLE db_datareader ADD MEMBER othor_ro;",
        "Database",
    ),
    "oracle": ("Connect Oracle", "GRANT CREATE SESSION TO othor_ro;", "Service name"),
    "snowflake": ("Connect Snowflake", "GRANT SELECT ON ALL TABLES IN DATABASE", "Warehouse"),
    "bigquery": ("Connect BigQuery", "roles/bigquery.jobUser", "Key file"),
    "redshift": ("Connect Redshift", "GRANT SELECT ON ALL TABLES IN SCHEMA public", "Database"),
    "clickhouse": ("Connect ClickHouse", "GRANT SELECT ON", "Database"),
}
# a made-up key, spelt in parts so no tracked file holds a key marker (tests/guards)
PEM = "-----" + "BEGIN PRIVATE " + "KEY-----\nMIIE\n-----" + "END PRIVATE " + "KEY-----\n"
KEY = json.dumps(
    {
        "type": "service_account",
        "project_id": "acme-dw",
        "client_email": "othor-ro@acme-dw.iam.gserviceaccount.com",
        "private_key": PEM,
    }
)


@pytest.mark.parametrize("kind", sorted(PANELS))
def test_each_connect_panel_renders_its_own_steps(env: Env, kind):
    _to_sources(env)
    h = _host(env)
    title, snippet, field = PANELS[kind]
    for url in (f"/setup/sources?panel=connect&kind={kind}", f"/sources?panel=connect&kind={kind}"):
        page = env.client.get(h + url)
        assert page.status_code == 200 and title in page.text, url
        assert snippet in page.text and field in page.text
        assert "that can write is refused." in page.text
    if kind in ("snowflake", "bigquery"):  # a cloud warehouse: no host and no firewall step
        assert "Behind a firewall?" not in page.text and 'name="host"' not in page.text
    else:
        assert "Behind a firewall? Allow our addresses" in page.text


def test_add_source_lists_nine_kinds(env: Env):
    _to_sources(env)
    h = _host(env)
    add = env.client.get(f"{h}/sources?panel=add").text
    assert "Other connectors · 9" in add
    for kind, (title, _s, _f) in PANELS.items():
        assert title.removeprefix("Connect ") in add
        assert f"panel=connect&amp;kind={kind}" in add
    for tile in ("ms", "or", "sf", "bq", "rs", "ch"):
        assert f"tile-kind conn {tile}" in add


@pytest.mark.parametrize(
    ("kind", "form", "message"),
    [
        ("sqlserver", {"host": "db.example.com"}, "Fill in host, database, user and password."),
        ("oracle", {"host": "db.example.com"}, "Fill in host, service name, user and password."),
        ("snowflake", {"account": "acme-erp"}, "Fill in account, database, user and a password or key."),  # noqa: E501
        ("bigquery", {}, "Paste the service account’s JSON key."),
        ("bigquery", {"key": '{"type": "authorized_user"}'}, "That isn’t a service account’s JSON key."),  # noqa: E501
    ],
)  # fmt: skip
def test_missing_details_are_said_in_plain_words(env: Env, kind, form, message):
    _to_sources(env)
    panel = f"/setup/sources?panel=connect&kind={kind}"
    r = _post(env, f"/sources/sql/{kind}/test", {"setup": "1", "go": "1", **form}, page=panel)
    assert r.status_code == 200
    text = r.text.replace("&#39;", "’").replace("'", "’")
    assert message in text
    assert not _db(env, Source)  # nothing saved


def test_bigquery_key_is_encrypted_and_never_shown(env: Env, monkeypatch):
    monkeypatch.setattr(
        "othor.jobs.scan_job.check_connection",
        lambda c: ConnectionCheck(True, "Connected · read-only · 12 tables", 40, 12),
    )
    _to_sources(env)
    h = _host(env)
    panel = "/setup/sources?panel=connect&kind=bigquery"
    form = {"key": KEY, "location": "asia-south1", "setup": "1", "go": "1"}
    r = _post(env, "/sources/sql/bigquery/test", form, page=panel)
    assert r.status_code == 200
    src = _db(env, Source)[0]
    assert src.kind == "bigquery" and src.config["database"] == "acme-dw"
    assert src.config["user"] == "othor-ro@acme-dw.iam.gserviceaccount.com"
    assert (
        src.config["location"] == "asia-south1" and src.config["host"] == "bigquery.googleapis.com"
    )
    assert "private_key" not in json.dumps(src.config)
    svc = env.app.state.services  # type: ignore[attr-defined]
    with svc.sf() as s, system_scope("test"):
        secret = credentials.load(s, svc.key, src.company_id, src.id)
    assert json.loads(secret["key"])["project_id"] == "acme-dw"
    page = env.client.get(f"{h}/sources?panel=connect&kind=bigquery&sid={src.id}").text
    assert PEM.split("\n")[0] not in page and "Reading as othor-ro@acme-dw" in page


def test_bigquery_key_that_signs_in_elsewhere_is_refused_before_saving(env: Env):
    _to_sources(env)
    panel = "/setup/sources?panel=connect&kind=bigquery"
    for extra in (
        {"token_uri": "http://169.254.169.254/latest"},
        {"universe_domain": "attacker.example"},
    ):
        key = json.dumps({**json.loads(KEY), **extra})
        r = _post(env, "/sources/sql/bigquery/test", {"key": key, "setup": "1"}, page=panel)
        assert "That key signs in somewhere other than Google." in r.text
        assert "169.254" not in r.text and "attacker" not in r.text
    assert not _db(env, Source)


def test_a_login_that_can_write_is_refused(env: Env, monkeypatch):
    monkeypatch.setattr(
        "othor.jobs.scan_job.check_connection",
        lambda c: ConnectionCheck(False, REFUSED, 30, None, ("DB_DATAWRITER",)),
    )
    _to_sources(env)
    h = _host(env)
    panel = "/setup/sources?panel=connect&kind=sqlserver"
    form = {
        "host": "erp.example.com",
        "port": "1433",
        "database": "erp_db",
        "user": "othor_rw",
        "password": "pw",
        "ssl": "require",
        "setup": "1",
        "go": "1",
    }
    r = _post(env, "/sources/sql/sqlserver/test", form, page=panel)
    sid = re.search(r'name="sid" value="([0-9a-f-]{36})"', r.text)
    sid_ = sid.group(1) if sid else str(_db(env, Source)[0].id)
    _jobs(env)
    r = env.client.get(f"{h}/sources/{sid_}/test-status?go=1", headers={"HX-Request": "true"})
    assert "This user can change data. Create a read-only user and try again." in r.text
    src = _db(env, Source, Source.id == uuid.UUID(sid_))[0]
    assert src.status == "draft"  # never connected


def test_snowflake_config_keeps_account_warehouse_and_role(env: Env, monkeypatch):
    monkeypatch.setattr(
        "othor.jobs.scan_job.check_connection",
        lambda c: ConnectionCheck(True, "Connected · read-only · 3 tables", 40, 3),
    )
    _to_sources(env)
    panel = "/setup/sources?panel=connect&kind=snowflake"
    form = {
        "account": "https://ACME-ERP.snowflakecomputing.com",
        "warehouse": "COMPUTE_WH",
        "role": "OTHOR_RO",
        "database": "ERP",
        "user": "OTHOR_RO",
        "password": "pw",
        "setup": "1",
        "go": "1",
    }
    _post(env, "/sources/sql/snowflake/test", form, page=panel)
    src = _db(env, Source)[0]
    assert src.config["account"] == "acme-erp"
    assert src.config["host"] == "acme-erp.snowflakecomputing.com" and src.config["port"] == 443
    assert (src.config["warehouse"], src.config["role"]) == ("COMPUTE_WH", "OTHOR_RO")


def test_a_validation_error_never_sends_a_password_or_key_back(env: Env):
    _to_sources(env)
    h = _host(env)
    pw, pem = "pw-SECRET-41", PEM.replace("MIIE", "MIIE-SECRET-42")
    bad_json = '{"type": "authorized_user", "refresh_token": "rt-SECRET-43"}'
    for kind, form in (
        ("snowflake", {"account": "acme-erp", "password": pw, "key": pem}),  # no database
        ("bigquery", {"key": bad_json}),
        ("sqlserver", {"host": "db.example.com", "password": pw}),  # no database or user
        ("oracle", {"host": "db.example.com", "password": pw}),
    ):
        panel = f"/setup/sources?panel=connect&kind={kind}"
        r = _post(env, f"/sources/sql/{kind}/test", {"setup": "1", "go": "1", **form}, page=panel)
        assert r.status_code == 200
        for secret in (pw, "MIIE-SECRET-42", "rt-SECRET-43"):
            assert secret not in r.text, kind
        page = env.client.get(h + panel).text
        assert pw not in page and "MIIE-SECRET-42" not in page
