# Spec Delta

## Purpose

Locks Python dependencies for reproducible builds, disables external network cover fetching by default, and bounds LLM request concurrency and latency to protect service stability.

## ADDED Requirements

### Requirement: Locked Python dependencies
The system SHALL provide an exact-version Python dependency lock file usable for reproducible installation.

#### Scenario: Install from lock file
- **WHEN** dependencies are installed from the lock file
- **THEN** all specified versions are pinned and installation succeeds

### Requirement: Safe external integration defaults
The system SHALL disable outbound cover fetching by default and expose LLM timeout, concurrency, and request budget as configurable settings with safe bounds.

#### Scenario: Default cover sources disabled
- **WHEN** no `COVER_SOURCES` environment variable is provided
- **THEN** outbound cover fetching is disabled

#### Scenario: LLM budget bounded
- **WHEN** `LLM_REQUEST_BUDGET_SEC` or `LLM_MAX_CONCURRENCY` is configured
- **THEN** agent execution respects the configured time and concurrency caps
