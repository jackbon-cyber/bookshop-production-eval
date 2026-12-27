# Spec Delta

## Purpose

Exposes process liveness and dependency readiness probes and emits structured request logs with a correlation identifier for operational monitoring and incident diagnosis.

## ADDED Requirements

### Requirement: Liveness and readiness probes
The system SHALL provide unauthenticated liveness and readiness endpoints that report dependency status without leaking secrets or stack traces.

#### Scenario: Liveness probe succeeds
- **WHEN** GET /healthz/live is called on a running process
- **THEN** HTTP 200 with status ok is returned

#### Scenario: Readiness probe reflects database availability
- **WHEN** GET /healthz/ready is called while the database is reachable
- **THEN** HTTP 200 with status ready is returned
- **WHEN** the database is unreachable
- **THEN** HTTP 503 with a non-sensitive status body is returned

### Requirement: Structured request logging
The system SHALL emit JSON-formatted logs containing timestamp, level, logger, message, and request identifier for each HTTP request.

#### Scenario: Request identifier echoed
- **WHEN** a client sends a request with X-Request-Id header
- **THEN** the response echoes the same X-Request-Id value

#### Scenario: Generated request identifier
- **WHEN** a client sends a request without X-Request-Id
- **THEN** the response contains a generated X-Request-Id and the log entry includes it

#### Scenario: Error details sanitized
- **WHEN** an internal exception occurs
- **THEN** the HTTP response does not expose absolute filesystem paths, credentials, or Python tracebacks
