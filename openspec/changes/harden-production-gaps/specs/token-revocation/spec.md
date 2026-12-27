# Spec Delta

## Purpose

Allows issued authentication tokens to be invalidated immediately on logout, password change, or account disablement so compromised or stale credentials cannot continue accessing the system.

## ADDED Requirements

### Requirement: Authenticated logout revokes current token
The system SHALL provide a logout endpoint that invalidates only the token presented by the caller.

#### Scenario: Logout invalidates token
- **WHEN** an authenticated user calls logout with their token
- **THEN** subsequent requests with that token return the unified error body with code 401

#### Scenario: Logout requires authentication
- **WHEN** an unauthenticated caller calls logout
- **THEN** the system returns the unified error body with code 401

### Requirement: Credential changes revoke prior tokens
The system SHALL revoke all previously issued tokens for a principal when their password is changed or their account is disabled.

#### Scenario: Password change revokes old tokens
- **WHEN** a user changes their password
- **THEN** a token obtained before the change is rejected with code 401

#### Scenario: Account disablement revokes tokens
- **WHEN** an administrator disables a reader account
- **THEN** existing tokens for that reader are rejected with code 401

### Requirement: Revocation isolation across principals
Revocation SHALL be scoped by both principal role and identity so admin and reader ID spaces never collide.

#### Scenario: Admin ID and reader ID do not collide
- **WHEN** admin with id=1 logs out
- **THEN** reader with id=1 retains a valid token
