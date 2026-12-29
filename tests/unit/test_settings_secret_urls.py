# SPDX-License-Identifier: Apache-2.0
"""URLs that carry a password are secrets in Settings (17 Dec 2026: the production database
password was printed in an operator's session). Neither repr, str, a model dump nor a traceback's
locals show them; code reads them with get_secret_value()."""

from __future__ import annotations

from othor.core.config import Settings

DB = "postgresql+psycopg://othor:s3cr3t-pw@db.internal:5432/othor"
SMTP = "smtps://user:mail-pw@relay.example:465"


def _settings() -> Settings:
    return Settings(_env_file=None, env="test", db_url=DB, smtp_url=SMTP)  # type: ignore[call-arg,arg-type]


def test_the_database_and_mail_urls_never_print() -> None:
    s = _settings()
    for shown in (repr(s), str(s), str(s.model_dump()), str(s.db_url), str(s.smtp_url)):
        assert "s3cr3t-pw" not in shown and "mail-pw" not in shown


def test_code_still_reads_the_urls() -> None:
    s = _settings()
    assert s.db_url.get_secret_value() == DB
    assert s.smtp_url.get_secret_value() == SMTP
