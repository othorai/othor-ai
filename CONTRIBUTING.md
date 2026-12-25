# Contributing to Othor AI

Thank you for helping. This page covers running Othor AI from source, the rules every change
keeps, and how contributions are accepted.

## Run it from source

You need Docker (with Compose) and [uv](https://docs.astral.sh/uv/). No Node.
On Windows, run them in a WSL 2 terminal (the checks are in the README's [See it in 5 minutes](README.md#see-it-in-5-minutes)).

To run the sample company from a fresh checkout, use:

```sh
make demo
```

This starts the services, seeds the sample databases, registers Indigo Thread Co. in the app
and runs the night of 1 November 2026. Open the sign-in link printed in the terminal.
To replay that same run, replace `RUN_UUID` below with the UUID after `started · run` in the
output (not the short number starting with `#`). The replay should report `identical`.

```sh
docker compose exec -T app othor replay RUN_UUID
```

If you only need the services and sample data, use these **instead**. Seeding alone does
not register `indigothread` in the app.

```sh
make dev     # the app, a metadata Postgres, two sample databases and a test mailbox
make seed    # load the sample data
```

Then open http://localhost:8000. Emails land in the test mailbox at http://localhost:8026.
Host ports avoid the usual defaults: metadata Postgres 5442, sample PostgreSQL 5443, sample
MySQL 3307, mail 1026/8026, app 8000 (each can be changed with an `OTHOR_*_PORT` variable).

```sh
make test-fast                       # no containers needed
make test                            # everything (needs make dev)
make lint type contracts spdx css    # what CI checks first
```

**Without Docker**, run your own PostgreSQL and MySQL, with a `sales_dw` and an `erp_db` database
and the logins in `docker/sample-postgres/` and `docker/sample-mysql/`. Two variables say where
they are; set them in the shell, since they aren't read from `.env`. `othor seed` uses the whole
URL, `othor demo` only its host and port (it reads as the read-only `othor_ro`):

```sh
export OTHOR_SAMPLE_MYSQL_URL=mysql+pymysql://root:root_dev@127.0.0.1:3306/erp_db
export OTHOR_SAMPLE_PG_URL=postgresql+psycopg://dw_admin:dw_admin_dev@127.0.0.1:5432/sales_dw
uv run othor migrate && uv run othor seed && uv run othor demo
```

## The rules every change keeps

These are why Othor AI can be trusted with a business's numbers. A change that breaks one is
not accepted, however useful it is.

1. **AI drafts, code computes.** No number shown, emailed, stored or ranked may come from a
   model. Numbers are inserted into text from computed results.
2. **Same inputs, same numbers.** The nightly run is deterministic; `othor replay` reproduces a
   run byte for byte, and CI fails if it doesn't.
3. **Read-only, in place.** Sources are read with read-only credentials; a login that can write
   is refused. No raw rows go to a model. Personal columns are found by name and left out: never
   stored, never shown, never used in a number and never sent to an AI model.
4. **The night needs no model.** Without one, the run, the detectors, the forecasts and the
   brief's numbers still work.
5. **Every figure has provenance:** its definition, SQL, test, parameters and run.
6. **Nothing a model drafts goes live until the owner applies it.**
7. **Self-hostable.** Nothing may depend on a service the customer's network couldn't run.
8. **Light.** Server-rendered pages with htmx and small local scripts; no front-end framework.

Code comments sometimes point to internal design notes (`docs/04`, `docs/plans/…`). Those aren't
in this repository; the code and its tests are the reference here.

## Sending a change

**Talk to us:** join us on [Discord](https://discord.gg/FNcEceSW2D) (#contributors for working on an issue, #help for setup questions), or ask in [GitHub Discussions](https://github.com/othorai/othor-ai/discussions).

Some issues carry a reward, a gift card or Othor AI goodies, paid when the change is merged: see [REWARDS.md](REWARDS.md).

Looking for a place to start? See the issues with a reward label (🎁 or 💰, every one is open for help: [REWARDS.md](REWARDS.md)) and [`good first issue`](https://github.com/othorai/othor-ai/labels/good%20first%20issue), or share an idea in [Ideas](https://github.com/othorai/othor-ai/discussions/246).


- Open an issue first for anything bigger than a small fix, so we can agree on the approach.
- Keep pull requests small, with tests. Engine code gets its tests first.
- Adding a statistical check? Follow [docs/adding-a-check.md](docs/adding-a-check.md).
- Every source file starts with its SPDX line (`make spdx` checks; `python scripts/check_spdx.py --fix` adds it).
- **The Contributor Licence Agreement.** Before your first pull request is merged, you sign the
  [CLA](CLA.md) (a bot asks on the pull request). It lets Othor AI Private Limited license your
  contribution under the project's licences, including future ones.

## Contributing without code

Telling people about Othor AI where it genuinely helps, writing about it, giving a talk, recording
a walkthrough or pointing us to a community we've missed are contributions too. Pick a place in
the [promotion issue](https://github.com/othorai/othor-ai/issues/256), or suggest one in
[the discussion](https://github.com/othorai/othor-ai/discussions/257). Never ask anyone for votes,
stars or likes, write in your own words, and always say you contribute to Othor AI. Once we've
checked a post, you're credited under Community in the README; no CLA is needed, since nothing
you make enters the code.

## Questions

Ask in a GitHub issue, or talk with us on [Discord](https://discord.gg/FNcEceSW2D). Security problems: please don't open an issue; see [SECURITY.md](SECURITY.md).
