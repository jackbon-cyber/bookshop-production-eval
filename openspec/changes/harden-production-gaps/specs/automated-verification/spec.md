# Spec Delta

## Purpose

Provides automated unit and integration tests plus a CI gate so regressions are detected before merge, and ensures shipped smoke fixtures match current API contracts.

## ADDED Requirements

### Requirement: Automated test suite
The repository SHALL include automated tests covering happy path and at least one failure path for each newly introduced public capability.

#### Scenario: Full test run passes
- **WHEN** `pytest -q` is executed in a clean environment
- **THEN** all tests pass with zero failures

#### Scenario: Failure path verified
- **WHEN** a test supplies an invalid or revoked credential
- **THEN** the system rejects the request and the test asserts the rejection

### Requirement: Continuous integration gate
The repository SHALL define a CI workflow that installs dependencies, runs tests, and checks compilation on every push and pull request.

#### Scenario: CI workflow present
- **WHEN** a pull request is opened
- **THEN** the defined workflow runs lint/compile and the test suite

### Requirement: Smoke fixture consistency
The shipped smoke test SHALL use valid notice type values accepted by the notice API.

#### Scenario: Smoke suite full pass
- **WHEN** `python scripts/smoke_test.py` is executed against the demo backend
- **THEN** all 69 assertions pass
