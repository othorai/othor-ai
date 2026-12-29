# SPDX-License-Identifier: Apache-2.0
"""#259: the sample companies' databases outside Docker. Their compose names (erp-db, sales-dw)
mean nothing to an app run with `uv run`, so the URLs `othor seed` reads say where they are;
without them every address stays as the containers reach it."""

from __future__ import annotations

import pytest

from tests.fixtures.sample_company import app_demo
from tests.fixtures.sample_saas import install as saas
from tests.fixtures.sample_us import install as us

every_sample = pytest.mark.parametrize(
    "config", [app_demo.CONFIG, us.CONFIG, saas.CONFIG], ids=["indigo", "us", "saas"]
)
MYSQL, PG = "OTHOR_SAMPLE_MYSQL_URL", "OTHOR_SAMPLE_PG_URL"


@pytest.fixture(autouse=True)
def no_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(MYSQL, raising=False)
    monkeypatch.delenv(PG, raising=False)


@every_sample
def test_without_the_variables_docker_stays_as_it_is(config, monkeypatch) -> None:
    assert app_demo.at_sample_hosts(config) == config
    assert {(c["host"], c["port"]) for c in config.values()} == {
        ("erp-db", 3306),
        ("sales-dw", 5432),
    }
    monkeypatch.setenv(MYSQL, "")  # set but empty: the same as not set
    assert app_demo.at_sample_hosts(config) == config


@every_sample
def test_only_the_host_and_port_come_from_the_urls(config, monkeypatch) -> None:
    """The URLs carry the admin login and Indigo Thread's database: a source keeps its own
    database and the read-only login."""
    monkeypatch.setenv(MYSQL, "mysql+pymysql://root:root_dev@127.0.0.1:3307/other")
    monkeypatch.setenv(PG, "postgresql+psycopg://dw_admin:dw_admin_dev@db.example:5443/other")
    got = app_demo.at_sample_hosts(config)
    moved = {"erp-db": ("127.0.0.1", 3307), "sales-dw": ("db.example", 5443)}
    for name, c in config.items():
        host, port = moved[c["host"]]
        assert got[name] == {**c, "host": host, "port": port}
        assert got[name]["user"] == "othor_ro"
        assert "root" not in str(got[name]) and "dw_admin" not in str(got[name])


def test_a_url_without_a_port_keeps_the_databases_usual_one(monkeypatch) -> None:
    monkeypatch.setenv(MYSQL, "mysql+pymysql://root:root_dev@127.0.0.1/erp_db")
    got = app_demo.at_sample_hosts(app_demo.CONFIG)
    assert (got["erp_db"]["host"], got["erp_db"]["port"]) == ("127.0.0.1", 3306)
    assert got["sales_dw"] == app_demo.CONFIG["sales_dw"]


@pytest.mark.parametrize("url", ["root:hunter2@localhost", "mysql://root:hunter2@localhost:x/erp"])
def test_a_url_that_isnt_one_is_named_without_its_password(url, monkeypatch) -> None:
    monkeypatch.setenv(MYSQL, url)
    with pytest.raises(ValueError, match=f"{MYSQL} isn't a database URL") as e:
        app_demo.at_sample_hosts(app_demo.CONFIG)
    assert "hunter2" not in str(e.value)
