# Spec Delta

## Purpose

Manages relational schema evolution through versioned migrations that are compatible with the existing SQL baseline and add new tables without destroying existing data.

## ADDED Requirements

### Requirement: Versioned migration chain
The system SHALL provide a versioned migration tool configuration with an initial baseline and a migration that adds the token revocation table.

#### Scenario: Upgrade from baseline database
- **WHEN** migration upgrade is run against an existing database created from `recommendation_system.sql`
- **THEN** only the token revocation table is added and existing rows are preserved

#### Scenario: Idempotent migration state
- **WHEN** migration upgrade is run twice
- **THEN** the second run reports no pending migrations and does not fail
