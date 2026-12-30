<div align="center">

<sub>A NEW SPECIES OF BUSINESS INTELLIGENCE</sub>

# Head of Intelligence for Enterprise Leaders.

**Analytic tradecraft as code** · **Classical signal analysis, not LLM guesswork** · **Every number computed, none generated**

[![Licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
[![Latest release](https://img.shields.io/github/v/release/othorai/othor-ai?label=release)](https://github.com/othorai/othor-ai/releases/latest)
[![Python 3.12](https://img.shields.io/badge/python-3.12-blue)](pyproject.toml)
[![Self-hostable](https://img.shields.io/badge/self--hostable-one%20image-0A7FA8)](docs/self-host.md)
[![Discord](https://img.shields.io/badge/Discord-join%20us-5865F2?logo=discord&logoColor=white)](https://discord.gg/FNcEceSW2D)

![A 30-second tour of Othor AI on the sample company: Home, the Morning Brief, a finding's How it's calculated, Sweep, the Action plan and the Business Model](docs/images/readme-tour.webp)

**Try it in one command** (Mac, Linux, or Windows with WSL 2; Docker installed):

```sh
curl -fsSL [https://othor.ai/install.sh](https://othor.ai/install.sh) | sh -s -- --local
```

[What is Othor AI](#what-is-othor-ai-in-1-minute) · [Quick start](#quick-start) · [Architecture](#architecture) · [Self-hosting](docs/self-host.md) · [Contributing](CONTRIBUTING.md) · [Rewards](REWARDS.md) · [Discord](https://discord.gg/FNcEceSW2D) · [We're hiring](https://github.com/othorai/othor-ai/discussions/2)

</div>

Othor AI is a self-hostable analytics engine that runs as a deterministic nightly batch. It
reads your operational databases in place, compiles a typed business model (the *Ontology*)
into SQL, materialises the confirmed metrics and their breakdowns, runs a battery of statistical detectors with
false-discovery-rate control, forecasts each series, and emits a ranked, provenance-linked
**Morning Brief** at 06:00. A language model is confined to drafting setup and phrasing; it is
never on the path that produces a number.

## What is Othor AI, in 1 minute

https://github.com/user-attachments/assets/3eab7dbf-8a4a-48d9-aff0-de6144c224fa

A one-minute introduction: what Othor AI is, and the Morning Brief it writes every day.

### Why it exists

- **AI has made dashboards a commodity.** Charts and reports that took analysts weeks now take
  seconds. What's still scarce is knowing *what to look at*: Othor AI looks across your
  numbers and their breakdowns every night, and reports only what matters.
- **Built on two disciplines:** intelligence tradecraft (how agencies collect, grade, connect
  and report signals) and classical signal analysis (noise, detection, changes hidden in
  averages, relationships that lead and lag).
- **For the leaders of a business or a group of companies,** not an analyst: it surfaces what
  shifts across plants, regions and companies, what teams don't raise, and what leaders never
  thought to ask.
- **Every finding carries its tradecraft:** how sure it is (Fact, Very likely, Likely, Possible, Check
  this or Unclear), where it came from, what it means for the business, and one question for a
  named person.
- **Othor does the exploring.** It picks what to compare, tests it and reports in plain words.
  The reader never builds the analysis; any data-science term is one click away.

### Rules it never breaks

- **AI drafts, code computes.** No number shown, emailed, stored or ranked comes from a model. A
  model's output that contains a number is discarded or replaced by the computed value.
- **Same inputs, same numbers.** The nightly run is deterministic (pinned libraries, seeded
  routines, an append-only run ledger), and `othor replay <run_id>` reproduces any night byte
  for byte. CI fails if it doesn't.
- **Read-only, in place.** Sources are read through read-only credentials; a role that can write
  is refused. No raw rows go to a model. Personal columns are found by name and left out: never
  stored, never shown, never used in a number and never sent to an AI model.
- **The nightly run needs no model.** If the model provider is down, the run, the detectors, the
  forecasts and the brief's numbers still work; the prose falls back to templates.
- **Every figure has provenance.** Every number, finding, forecast and brief sentence can show
  its definition, SQL, test, parameters, spec version and run.
- **Nothing AI drafts goes live until a person applies it.**
- **Runs where your data lives.** One image, configured by environment and a data directory;
  nothing depends on a service only Othor could host.
- **Small bills.** Model tokens only for words (setup drafts, brief prose, chat answers, Big
  Picture, Weekly Digest stories, write-ups and suggestions), never for the nightly run or a
  number; incremental reads; a database’s results stored, not its tables copied (a Google Sheets tab is stored, without its personal columns).

![Morning Brief: the headline, computed figures with sparklines, goals with their likely range, and ranked findings with their charts](docs/images/morning-brief.webp)
<sub>Rendered from Indigo Thread Co., the invented sample company the test suite generates.</sub>

## The design problem

Business intelligence usually spends one of two scarce resources and still under-delivers:

| Approach | Compute / tokens | Human effort | Coverage |
|---|---|---|---|
| **Dashboards + analysts**: humans author queries and read charts | Low | High: every question is hand-built | Only what someone thought to ask |
| **LLM-first agents**: a model plans queries and writes the answer | High, scales with data and questions | Lower | Non-deterministic; numbers can be hallucinated |
| **Othor AI**: a compiled spec, exhaustive tests, a model only for prose | Near zero at run time | Minimal | The numbers and their breakdowns, every night |

Measured on the sample company (≈205k rows, 29 metrics, release 0.19, AWS `t3a.large`):

| | Cost | Wall time |
|---|---|---|
| **Setup** (model drafts the business model and metrics) | $0.60 in tokens, once | one afternoon of review |
| **Nightly run**: 294 hypothesis tests, 154 SQL queries | **0 model calls** | 28 s (47.9 s cold) |
| **Replay** of that night | 0 model calls | 15.8 s, byte-identical |
| **Brief prose** (optional) | about 2¢ per brief a day | pages served in < 140 ms |

Without a model provider configured, everything above still runs; the prose layer falls back to
deterministic templates.

## Detection

Each night every series and breakdown goes through eleven detectors, each a pure function from a
materialised frame to typed results with a p-value, effect size and money at stake:

| Detector | Method |
|---|---|
| Net hiding gross | additive decomposition of a total; offsetting component moves against the net change |
| Changepoint | PELT (`ruptures`, L2 cost) on the weekly series, penalty scaled to the series' noise |
| Rising variance | dispersion (p10–p90 spread) trending while the level holds |
| Forecast breach | a closed period against the forecast stored *before* it (never a refit) |
| Broken relationship / Lead–lag | declared metric pairs: rolling correlation breaks; cross-correlation lag |
| Concentration | share of value held by the top-k entities, and its trend |
| Missing records | entities still flagged active with no events past their expected cadence |
| Process artefact | value distributions with suspicious mass (rounding, defaults, cut-offs) |
| Cross-source contradiction | the same fact in two systems, reconciled on shared keys |
| Bimodal average | Hartigan's dip test plus a 2-component Gaussian mixture by EM, selected by BIC |

All p-values in a run are corrected together with **Benjamini–Hochberg** (default q = 0.01).
Survivors pass materiality, known-pattern and dedup gates, then get an analytic grade borrowed
from intelligence tradecraft (**Measured**, **Assessed · High/Medium/Low**, **Needs confirmation**,
**Not determinable**), shown in plain words (Fact, Very likely, Likely, Possible, Check this, Unclear),
and are ranked by money at stake, urgency and confidence.

![Sweep: the night's detector coverage, test counts with FDR, and graded findings](docs/images/sweep.webp)

**Forecasting** uses `statsmodels` `ETSModel` candidates chosen by AICc, then a rolling-origin
backtest per series: the candidate must beat a seasonal-naive (or last-value) baseline by a
margin or the baseline is used, and it abstains when history is too short. P10/P50/P90 bands
come from the chosen method's out-of-sample errors, widened until they would have covered its own
backtest; goals are projected against their targets.

## Determinism and provenance

- **Pinned everything:** `uv.lock`, base image by digest, Tailwind standalone binary by SHA-256.
  Randomised routines are seeded from `sha256(spec hash | run date | series id)`, never a run id
  or the clock.
- **Append-only, hash-chained run ledger:** `run_hash = sha256(prev | number | kind | spec | image | input | output)`.
  `othor replay <run_id>` re-executes a sealed run from its stored inputs and must produce the
  same bytes; CI fails otherwise.
- **Provenance on every figure:** definition, compiled SQL, test, parameters, spec version and
  run, one click from the UI.

![A finding's How it's calculated view: the hypothesis it tested, the chart of how it moved, and the four gates with their statistics](docs/images/how-it-was-calculated.webp)

## The model boundary

- One `ModelGateway`; every prompt is a versioned file, every call is logged with prompt id,
  version, token counts and an input hash (cached).
- **Numeric guard:** any numeral in model output that isn't in the computed input JSON fails the
  guard; the sentence is dropped or replaced from the computed value.
- Inputs are schema and computed summaries, and the words of the documents you upload and the
  messages you type, with email addresses and phone numbers masked: no raw rows, no personal
  columns. PDFs and images you upload are sent as they are. The engine can't import the AI layer at all (an `import-linter` contract in CI).

## Security model

- **Read-only:** the connection test inspects the login (PostgreSQL role attributes, memberships
  and object privileges, MySQL `SHOW GRANTS`) and refuses one with write or admin rights on what
  it reads. No check sees every way a database can be set up, so give Othor AI a login made for
  reading only.
- **Personal columns:** found by name and left out: never stored, never shown, never used in a
  number and never sent to an AI model. For a database, a query guard also rejects SQL that
  names one.
- **Secrets:** source credentials encrypted with AES-256-GCM under a per-install instance key;
  nothing calls home. Enterprise licences are Ed25519-signed and verified offline.

## Architecture

```
sources (9 kinds: PostgreSQL · MySQL · SQL Server · Oracle · Snowflake · BigQuery ·
         Redshift · ClickHouse · Google Sheets; read-only, incremental)
   │
   ▼
Ontology (typed, versioned records) ──compile──▶ spec (SQL + rules, hashed)
   │
   ▼  nightly, APScheduler + idempotent job table
materialise → derive → probes → forecast → detect (BH-FDR) → grade → rank → brief → seal (ledger)
   │                                                                              │
   ▼                                                                              ▼
DuckDB + Parquet on the data volume (results, not copies)       Morning Brief: web · email (PNG charts) · PDF
```

Python 3.12 · FastAPI + Jinja2 + htmx (server-rendered, no SPA) · SQLAlchemy 2 + Alembic
(PostgreSQL, SQLite-compatible schema) · DuckDB / Parquet · pandas, numpy, scipy, statsmodels,
ruptures · charts as a `ChartSpec` rendered to SVG/PNG on the server · one container image,
configured by environment variables and a data directory.

## See it in 5 minutes

Needs Docker with Compose v2, [uv](https://docs.astral.sh/uv/) and `make`. It runs on Linux and
macOS as it is. `make doctor` checks all of this, and the ports below, before you start.

**Windows:** use a WSL 2 terminal for `make demo` and every other `make` command; PowerShell and
cmd won't run the Makefile. Check three things first:

- `wsl -l -v` (in PowerShell) lists your Linux distribution with `VERSION 2`; `wsl --set-version
  <distro> 2` converts it.
- Docker Desktop has WSL integration turned on for that distribution (Settings › Resources › WSL
  integration).
- Inside WSL, uv and `make` are installed (`sudo apt install make` on Ubuntu), and `docker version`
  answers with both a Client and a Server section.

```sh
git clone [https://github.com/othorai/othor-ai.git](https://github.com/othorai/othor-ai.git) && cd othor-ai
make demo                            # or: make demo CURRENCY=INR
```

This starts the app with its databases, loads Indigo Thread Co. (an invented textile company with
planted patterns) into a sample MySQL and PostgreSQL, sets it up in the app as a leader would
(sources connected read-only, Business Model confirmed, in US dollars and New York time) and runs
the night of 1 November 2026. It ends by printing a one-time sign-in link: open it within 15
minutes and you land on Home. Then open the Morning Brief, Sweep and the Business Model. No model
key is needed: the brief's sentences come from templates.

If the link has expired, sign in at http://othor.localhost:8000/login as
`owner@indigothread.example`; the six-digit code arrives in the bundled mail catcher at
http://localhost:8026. The stack uses host ports 8000, 8026, 1026, 5442, 5443 and 3307; if one is
taken, set `OTHOR_APP_PORT`, `OTHOR_MAILPIT_PORT`, `OTHOR_SMTP_PORT`, `OTHOR_META_DB_PORT`,
`OTHOR_SALES_DW_PORT` or `OTHOR_ERP_DB_PORT` before `make demo`. `make down` stops it.
On WSL or Linux, a clone that ran `make demo` before 0.43.4 may have a root-owned `data/` folder;
if the seed stops with `PermissionError`, run `sudo chown -R $USER:$USER data`, then `make demo`.

## Quick start

### Which setup fits?

| Path | Best for | Entry point |
|---|---|---|
| **Demo (Indigo Thread Co.)** | First look locally with sample DBs & Mailpit | `make doctor` → `make demo` (or `CURRENCY=INR`) |
| **Self-host (Docker)** | Running on your machine or a server | `cp .env.selfhost.example .env` → `compose.selfhost.yml` |
| **From source** | Contributors, tests, and replay checks | `make dev && make seed`, `make test`, `othor replay <run_id>` |

```sh
curl -fsSL [https://othor.ai/install.sh](https://othor.ai/install.sh) | sh             # asks: this computer or a server
curl -fsSL [https://othor.ai/install.sh](https://othor.ai/install.sh) | sh -s -- --local   # try it here: [https://othor.localhost](https://othor.localhost)
```

It checks Docker, writes `.env` with new secrets, starts Othor AI and prints the address. By hand:

```sh
git clone [https://github.com/othorai/othor-ai.git](https://github.com/othorai/othor-ai.git) && cd othor-ai
cp .env.selfhost.example .env        # OTHOR_DOMAIN, OTHOR_SECRET_KEY, POSTGRES_PASSWORD, OTHOR_SMTP_URL
docker compose -f compose.selfhost.yml up -d
```

Caddy terminates TLS (ACME, or an internal CA / your own certificate); `migrate` runs as a
one-shot service before `web` and `worker`. Details: **[docs/self-host.md](docs/self-host.md)**.

From source:

```sh
make dev && make seed                 # app, metadata Postgres, sample PostgreSQL/MySQL, Mailpit
make test                             # unit, detector goldens, integration, replay
othor run --company indigothread --date 2026-11-01
othor replay <run_id>
```

## Open core and Enterprise Edition

This repository is the **open core**. The **Enterprise Edition** (`othor-ee`) adds features
through the same plug-in entry-point group (`othor.plugins`) this repository exposes.

| | Open core (this repository) | Enterprise Edition |
|---|---|---|
| Nightly engine: looks across your numbers and their breakdowns, replayable byte for byte | ✓ | ✓ |
| All 11 detectors, with false-discovery-rate control | ✓ | ✓ |
| In every brief: where the headline numbers are heading | ✓ | ✓ |
| Morning Brief (page, email, PDF), Sweep, Summary, Big Picture | ✓ | ✓ |
| Business Model, Ask Othor AI | ✓ | ✓ |
| Sources: PostgreSQL, MySQL, SQL Server, Oracle, Snowflake, BigQuery, Redshift, ClickHouse, Google Sheets (read-only) | ✓ | ✓ |
| Look back: why a closed period went the way it did | | ✓ |
| Dashboards: groups of numbers your business isn't watching yet, and your own | | ✓ |
| Forecasts: a page of what’s ahead for every number, and how far it can see | | ✓ |
| Weekly Digest: your week as a newspaper’s data page, every Monday (page, email, PDF) | | ✓ |
| External signals: exchange rates, cotton, rainfall, tested against your numbers | | ✓ |
| Othor MCP: ask from Claude, ChatGPT or your own AI | | ✓ |
| Companies per install | One | Several |
| Licence | Apache-2.0 | Commercial licence key, verified offline |
| Support | Community (GitHub issues) | Enterprise-grade |

**Try the Enterprise Edition hosted:** a [14-day free trial on othor.ai](https://othor.ai), no
credit card needed.

## Thanks

Contributors who signed the [CLA](CLA.md) ([how to contribute](CONTRIBUTING.md)):

- Jeswin Christie ([@NIGHTFURY609](https://github.com/NIGHTFURY609)): the Windows (WSL 2) setup note and the first self-host report ([PR #1](https://github.com/othorai/othor-ai/pull/1))
- Geetansh Goyal ([@geetxnshgoyal](https://github.com/geetxnshgoyal)): `make doctor`, the preflight check before `make demo` ([PR #7](https://github.com/othorai/othor-ai/pull/7)), and the report of the monthly AI-cap tests failing from 1 Dec ([issue #204](https://github.com/othorai/othor-ai/issues/204))
- [@Pranay2603](https://github.com/Pranay2603): the root-owned data/ folder on WSL and Linux and its README note ([PR #12](https://github.com/othorai/othor-ai/pull/12)), fixed by `make dev` creating data/sample
- Anirban Ghosh ([@kekubhai](https://github.com/kekubhai)): the report on the MySQL and PostgreSQL read-only grant check (fixed in 0.44), and the number guard's scale check: "₹2 L" in the input no longer lets a model write "2 crore" ([PR #83](https://github.com/othorai/othor-ai/pull/83)), the tests on Windows ([PR #228](https://github.com/othorai/othor-ai/pull/228), [PR #229](https://github.com/othorai/othor-ai/pull/229)), and a self-host backup published only when complete ([PR #263](https://github.com/othorai/othor-ai/pull/263))
- Kirubel Sentayehu ([@kira-1011](https://github.com/kira-1011)): `make doctor` reads the port overrides from `.env`, as Docker Compose does ([PR #17](https://github.com/othorai/othor-ai/pull/17))
- [@anhad005](https://github.com/anhad005): `make doctor` suggests only ports it checked are free ([PR #219](https://github.com/othorai/othor-ai/pull/219)), and an empty `othor_site/` is no longer taken for the website plug-in in tests ([PR #220](https://github.com/othorai/othor-ai/pull/220))
- [@Swagathreddy08](https://github.com/Swagathreddy08): `make demo` seeds through the sample database ports Compose actually published ([PR #78](https://github.com/othorai/othor-ai/pull/78))
- [@Aryanssingh6](https://github.com/Aryanssingh6): the WSL 2 Docker socket report behind `make doctor`'s permission guidance ([PR #222](https://github.com/othorai/othor-ai/pull/222))
- [@YashChaudhari999](https://github.com/YashChaudhari999): `make doctor` counts a port held only on 127.0.0.1 as taken ([PR #226](https://github.com/othorai/othor-ai/pull/226))
- [@ANDROIDHASSAN](https://github.com/ANDROIDHASSAN): Postgres on a SQL_ASCII database ([PR #266](https://github.com/othorai/othor-ai/pull/266)), the address review board ([PR #264](https://github.com/othorai/othor-ai/pull/264)) the open-core test skip ([PR #265](https://github.com/othorai/othor-ai/pull/265)) and every colour in the stylesheet through a token, the first part of dark mode ([#236](https://github.com/othorai/othor-ai/issues/236), [PR #258](https://github.com/othorai/othor-ai/pull/258))
- [@adhirajgaharwar](https://github.com/adhirajgaharwar): the SQL_ASCII report and diagnosis ([issue #260](https://github.com/othorai/othor-ai/issues/260))
- [@ASURAA777](https://github.com/ASURAA777): the guide to adding a check ([PR #282](https://github.com/othorai/othor-ai/pull/282)), and the report of the test that read a developer's `.env` ([issue #234](https://github.com/othorai/othor-ai/issues/234))
- Gaurav Tiwari ([@Gauravtiwari31](https://github.com/Gauravtiwari31)): `othor demo` with the sample databases outside Docker ([PR #284](https://github.com/othorai/othor-ai/pull/284))
- Mohamad Shafeez ([@mohamad-shafeez](https://github.com/mohamad-shafeez)): a night no longer stops on a number whose total is zero ([PR #303](https://github.com/othorai/othor-ai/pull/303))
- Rupam Ghosh ([@rupamghosh2006](https://github.com/rupamghosh2006)): Google Sheets amounts without a thousands separator ([PR #297](https://github.com/othorai/othor-ai/pull/297)), a shortened tab ([PR #298](https://github.com/othorai/othor-ai/pull/298)), and the steps to run and replay the sample company ([PR #299](https://github.com/othorai/othor-ai/pull/299))
- Ashish Ponkiya ([@ashishponkiya](https://github.com/ashishponkiya)): refunds in brackets in Google Sheets ([PR #302](https://github.com/othorai/othor-ai/pull/302))
- Keshav Raj ([@rajkeshav0012](https://github.com/rajkeshav0012)): the financial year in a Google Sheets tab's title ([PR #301](https://github.com/othorai/othor-ai/pull/301))

### Community

People who tell others about Othor AI, write about it, give talks, record videos or point us to
the right places (📣 promotion · 📝 writing · 📢 talk · 📹 video · 🤔 ideas). No CLA is needed for
these. Take part through the [promotion issue](https://github.com/othorai/othor-ai/issues/256),
or talk with us on [Discord](https://discord.gg/FNcEceSW2D).

No one yet: the first post, talk or video checked against the promotion issue's rules goes here.

[Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md) ·
[Apache-2.0](LICENSE) · "Othor AI" is a registered trademark ([TRADEMARKS.md](TRADEMARKS.md))
