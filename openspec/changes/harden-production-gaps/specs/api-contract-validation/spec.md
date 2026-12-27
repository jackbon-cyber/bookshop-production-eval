# Spec Delta

## Purpose

Enforces typed request validation on core write endpoints and translates framework validation errors into the existing unified Chinese business error envelope.

## ADDED Requirements

### Requirement: Typed core write requests
The system SHALL validate core write endpoints with typed request models instead of untyped dictionaries, while preserving the existing `{"code","msg","data"}` response envelope.

#### Scenario: Valid login payload accepted
- **WHEN** a client posts a well-formed login request
- **THEN** the endpoint returns the standard code/msg/data envelope with a token

#### Scenario: Invalid login payload rejected
- **WHEN** a client omits required fields or sends wrong types
- **THEN** the system returns the unified error body with code 400 and a Chinese message, not a Pydantic English traceback

### Requirement: Unified validation error envelope
The system SHALL convert request validation failures into the same `{"code","msg","data"}` structure used by business errors.

#### Scenario: Validation error shape consistent
- **WHEN** any Pydantic validation error occurs on a core write endpoint
- **THEN** the response body contains code, msg, and data keys and msg is human-readable Chinese
