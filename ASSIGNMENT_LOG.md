# Othor AI Assignment Progress Log

## Environment

- OS: Ubuntu on WSL2
- Python: 3.12.16
- Pytest: 9.2.0
- Docker Desktop: 4.89.0
- Docker Engine: 29.7.2
- Docker Compose: v5.5.0
- uv: 0.13.10
- Make: 4.4.1
- Repository: ~/othor-ai

## Part 1: Self-hosting experience

### Startup and verification

- Started the development environment using `make demo`.
- Verified that the Othor application was accessible at `http://othor.localhost:8000`.
- Verified the local Mailpit interface at `http://localhost:8026`.
- Confirmed that the Docker services were running.

### Services verified

- Othor application
- CSS service
- Worker
- Metadata PostgreSQL
- Sample MySQL
- Sales Data Warehouse PostgreSQL
- Mailpit

Mailpit was used to inspect locally captured email output. No real external email delivery was verified.

### Snags and investigation

- Configured Docker Desktop and WSL2 integration so Docker commands could run from Ubuntu.
- Added the WSL user to the Docker group to resolve Docker permission issues.
- Checked the host ports used by the Othor services.
- Investigated occupied-port behavior using temporary Docker containers.
- Confirmed that Docker rejects a second container attempting to publish an already allocated host port.
- Confirmed that a Python socket bind also detects a port published by Docker as occupied.
- Tested the doctor script against a port occupied by a temporary Docker container.
- Verified that the alternative-port search skips ports reserved by other Othor services.
- Tested a successful alternative port using a temporary Nginx container and confirmed an HTTP 200 response.
- Investigated a time-of-check/time-of-use race: a port can become occupied after the doctor checks it but before Docker binds it. This is an inherent limitation of preflight checks, not a guarantee that a later bind will succeed.

### Test execution

- The full test suite collected 3,106 tests.
- Full-suite execution was interrupted during E2E testing. Full-suite success has not been established.
- Identified `tests/e2e/test_events.py` as a slow test.
- Ran the isolated test with `OTHOR_EVENT_NIGHTS=1`.
- The isolated test passed in 143.15 seconds.
- SciPy emitted a precision-loss `RuntimeWarning` during execution. The test still passed.

## Part 2: make doctor improvements

### Original problem

The original `scripts/doctor.py` checked whether configured host ports were occupied, but its alternative-port handling did not adequately account for ports reserved by other Othor services or the possibility that no suitable alternative was available.

It also relied on process environment variables rather than reading port overrides from the project's `.env` file.

### Implementation

Modified `scripts/doctor.py`.

Added:

- `read_env_file()` to read simple key-value entries from the project's `.env` file using the Python standard library.
- `port_value()` to resolve port overrides, prioritizing process environment variables over `.env` values.
- `configured_ports()` to collect the ports configured for Othor services.
- `find_available_port()` to search for an available alternative while skipping reserved ports.
- Error handling for unreadable `.env` files.

Updated `check_port()`:

- Validates port numbers.
- Detects duplicate port assignments.
- Checks whether the configured port is available.
- Avoids recommending ports reserved by other Othor services.
- Recommends an available alternative when one is found.
- Reports an actionable error when no suitable alternative is found within the search range.

The implementation uses Python's standard library and does not introduce an additional dependency.

### Tests

Modified `tests/unit/test_doctor.py`.

Added regression coverage for:

- Alternatives skipping ports reserved by other services.
- No available alternative port.
- `.env` port overrides.
- Quoted values and inline comments.
- Process environment variables taking precedence over `.env`.
- Invalid `.env` port values.
- Missing `.env` files.
- Unreadable `.env` files.
- Malformed quoted port values.

### Validation results

Final verified results:

- Doctor unit tests: 34 passed.
- Ruff lint: passed.
- Ruff formatting: passed; 870 files already formatted.
- MyPy: passed; no issues in 248 source files.
- Import contracts: 6 kept, 0 broken.
- `git diff --check`: passed.
- Isolated E2E test: 1 passed in 143.15 seconds.
- Full suite: 3,106 tests collected; execution interrupted during E2E testing. Full-suite success has not been established.

### Performance experiment

Compared the original and modified doctor implementations over 30 runs each.

| Measurement | Original | Modified |
|---|---:|---:|
| Median runtime | 119.71 ms | 115.32 ms |
| Mean runtime | 161.49 ms | 123.70 ms |
| Minimum runtime | 98.85 ms | 101.84 ms |
| Maximum runtime | 492.09 ms | 262.18 ms |

The measured median difference was approximately -3.66%. This small difference should not be treated as evidence of a meaningful performance improvement. The experiment did not establish a performance regression.

## Limitations and observations

- The full test suite was not completed.
- The isolated E2E test passed, but emitted a SciPy precision-loss warning.
- Port availability checks cannot eliminate the race between checking a port and Docker subsequently binding it.
- Installation duration was not reliably measured and is therefore not reported.
- The doctor script provides preflight guidance; it cannot guarantee that a port remains available after the check.
