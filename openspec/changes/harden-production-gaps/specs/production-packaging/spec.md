# Spec Delta

## Purpose

Provides reproducible container build and single-instance orchestration so the service can be started with one command and run behind a reverse proxy without relying on developer-machine setup.

## ADDED Requirements

### Requirement: Reproducible container image
The system SHALL provide a container image definition that builds both backend and frontend assets deterministically from committed manifests.

#### Scenario: Build image from clean checkout
- **WHEN** a user builds the image from a clean checkout
- **THEN** the build succeeds using committed dependency manifests without interactive input

#### Scenario: Sensitive files excluded from build context
- **WHEN** a `.env` or local virtual environment exists in the working directory
- **THEN** the container build context excludes it

### Requirement: Single-instance orchestration
The deployment configuration SHALL start the API with exactly one worker process and declare all required services, volumes, and health checks.

#### Scenario: Compose configuration validated
- **WHEN** the user validates the compose configuration
- **THEN** it passes schema validation and declares a single API worker

#### Scenario: Secret key enforcement at container start
- **WHEN** `APP_SECRET_KEY` is missing or a known placeholder
- **THEN** the API container refuses to start and emits an explicit error message

### Requirement: Reverse proxy template
The system SHALL provide a reverse proxy configuration that serves built frontend assets and forwards API traffic with client IP headers and sufficient timeouts for LLM requests.

#### Scenario: Proxy forwards API and static assets
- **WHEN** a request arrives for an API path or a frontend route
- **THEN** the proxy routes it to the API or the built frontend respectively
