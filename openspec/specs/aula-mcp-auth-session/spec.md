# aula-mcp-auth-session Specification

## Purpose
TBD - created by archiving change add-aula-cowork-mcp-plugin. Update Purpose after archive.
## Requirements
### Requirement: First-run authentication bootstrap
The MCP plugin SHALL detect when no reusable AULA credentials are available and SHALL guide the user through an interactive MitID authentication flow to establish an authenticated session.

#### Scenario: No stored credentials on startup
- **WHEN** the plugin starts and no valid credential state exists
- **THEN** it reports that interactive authentication is required and provides a bootstrap path for the user to complete MitID login

#### Scenario: First authenticated session captured
- **WHEN** the user completes the bootstrap flow successfully
- **THEN** the plugin stores the resulting session artifacts needed for future authenticated requests

### Requirement: Access token renewal from refresh token
The MCP plugin SHALL attempt to renew its access token by using the currently stored refresh token before making authenticated API requests whenever the access token is missing or expired.

#### Scenario: Expired access token with valid refresh token
- **WHEN** an authenticated request is about to run and the stored access token is expired but the refresh token is still valid
- **THEN** the plugin refreshes the access token and continues without requiring a new MitID login

#### Scenario: Access token still valid
- **WHEN** an authenticated request is about to run and the stored access token is still valid
- **THEN** the plugin reuses the current token without performing a refresh request

### Requirement: Expired refresh recovery
The MCP plugin SHALL detect when refresh-based renewal can no longer succeed and SHALL require a new interactive MitID login instead of repeatedly retrying an invalid session.

#### Scenario: Refresh token rejected by AULA
- **WHEN** the token refresh endpoint indicates that the stored refresh token is expired, revoked, or otherwise invalid
- **THEN** the plugin marks the session as requiring reauthentication and prompts for a new MitID bootstrap flow

#### Scenario: Session-only fallback becomes stale
- **WHEN** the plugin is operating with session cookies and determines that the stored session is no longer usable
- **THEN** the plugin refuses further authenticated calls until the user completes a new login bootstrap

### Requirement: Local credential persistence
The MCP plugin SHALL persist the credential state required for restart-safe operation, including enough metadata to determine whether refresh, reuse, or reauthentication is needed.

#### Scenario: Plugin restarts after previous login
- **WHEN** the plugin starts after a successful earlier authentication
- **THEN** it loads the saved credential state and decides whether to reuse, refresh, or replace the stored session

#### Scenario: Sensitive values are logged
- **WHEN** the plugin emits operational logs during auth or refresh flows
- **THEN** it omits raw access tokens, refresh tokens, and full session-cookie values from those logs

