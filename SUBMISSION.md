# Othor AI Internship Assessment
## Submission

## Part 1: Self-hosting Othor AI

I successfully set up and ran Othor AI locally using Ubuntu on WSL2 and Docker Desktop.

I used `make demo` to start the development environment and verified that the application was accessible at `http://othor.localhost:8000`.

I also verified the local Mailpit interface at `http://localhost:8026` and confirmed that the application services and supporting databases were running.

### Environment

- Ubuntu on WSL2
- Python 3.12.16
- Docker Desktop 4.89.0
- Docker Engine 29.7.2
- Docker Compose 5.5.0
- uv 0.13.10

### Main challenges

During setup and testing, I investigated Docker permissions, port conflicts, and slow E2E test execution.

I also experimented with Docker-published ports to understand how occupied ports are detected and how alternative ports can be selected safely.

The full test suite collected 3,106 tests, but I interrupted execution during E2E testing. I separately ran the event E2E test with `OTHOR_EVENT_NIGHTS=1`, which passed in 143.15 seconds.

The detailed setup process, commands, issues, experiments, and validation results are documented in `ASSIGNMENT_LOG.md`.

## Part 2: Improvements to scripts/doctor.py

I improved the preflight checker to make port validation more useful when running Othor AI locally.

### Changes implemented

1. Added `.env` file support using Python's standard library.
2. Made process environment variables take precedence over `.env` values.
3. Added validation for configured port values.
4. Added detection of duplicate port assignments.
5. Added `configured_ports()` to identify ports reserved by other Othor services.
6. Added `find_available_port()` to search for available alternatives without recommending reserved ports.
7. Added handling for cases where no suitable alternative port is available.
8. Added error reporting when the project's `.env` file cannot be read.

### Tests added

Added regression tests covering:

- Alternative-port selection when other Othor services have reserved ports.
- Cases where no alternative port is available.
- `.env` port overrides.
- Quoted values and inline comments.
- Process environment precedence over `.env`.
- Invalid port values.
- Missing `.env` files.
- Unreadable `.env` files.
- Malformed quoted port values.

### Validation

- Doctor unit tests: 34 passed.
- Ruff lint and formatting: passed.
- MyPy: no issues in 248 source files.
- Import contracts: 6 kept, 0 broken.
- `git diff --check`: passed.

The implementation uses the Python standard library and introduces no additional dependency.

## Part 3: Community engagement

### 1. How would you help Windows users get started with Othor AI?

I would recommend using WSL2 with Ubuntu and Docker Desktop rather than trying to run the development environment directly through a Windows-native setup.

My onboarding approach would be:

1. Help users install and configure WSL2 with an Ubuntu distribution.
2. Set up Docker Desktop and enable WSL integration.
3. Verify that Docker commands work from the Ubuntu terminal.
4. Install Git, Python, uv, and Make.
5. Clone the Othor repository inside the WSL filesystem.
6. Run `make doctor` to identify missing dependencies, Docker issues, and port conflicts.
7. Run `make demo` and verify that the application and Mailpit are accessible.

I would also improve the Windows onboarding documentation with screenshots, common error messages, troubleshooting instructions, and a clear explanation of Docker Desktop's WSL integration.

The objective would be to help new contributors reach a working local environment without needing to understand every internal component first.

### 2. How would you identify your first issue to work on?

I would begin by exploring the repository structure, README, contribution guidelines, existing issues, and test conventions.

I would look for issues that are:

- Clearly reproducible.
- Small enough to understand and complete independently.
- Relevant to the existing codebase.
- Not already being addressed by another contributor.

I would initially prioritize documentation gaps, onboarding problems, validation issues, and bugs with clear reproduction steps.

Before implementing a fix, I would reproduce the issue, understand the expected behavior, inspect related code, and identify the appropriate tests.

I would then implement the smallest reasonable change, add regression coverage where appropriate, run the relevant checks, and submit a focused pull request with a clear explanation.

### 3. What three activities would you focus on during your first month?

**Activity 1: Understand the project and development workflow**

During the first week, I would focus on understanding Othor's architecture, its major components, development environment, testing conventions, and contribution workflow.

I would also get the project running locally and document any onboarding difficulties I encounter.

**Activity 2: Contribute a focused bug fix or improvement**

During the second and third weeks, I would select a well-defined issue, reproduce it, investigate its cause, implement a fix, add tests, and submit a pull request.

I would use code reviews as an opportunity to understand the project's standards and improve the quality of my contributions.

**Activity 3: Participate in the community and improve documentation**

Throughout the month, I would participate in discussions, help answer questions where I can, review documentation for gaps, and share useful findings from my onboarding experience.

I would aim to become a reliable contributor who understands both the technical project and the needs of its users.
