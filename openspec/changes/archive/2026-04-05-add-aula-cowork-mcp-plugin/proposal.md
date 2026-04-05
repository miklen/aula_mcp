## Why

Claude Cowork needs a stable way to retrieve AULA data without relying on manual browser use, but AULA has no official public API and requires MitID-based login. We already have working knowledge and reference implementations for session capture, token refresh, and API usage, so this is the right time to package that into an MCP plugin that Cowork can use directly.

## What Changes

- Add an MCP server plugin that exposes AULA data to Claude Cowork through well-scoped tools.
- Implement an authentication/session manager that reuses a valid refresh token when possible and falls back to an interactive MitID login when no valid refresh token exists.
- Persist and refresh AULA credentials locally so the plugin can survive restarts and keep the session usable over time.
- Add API client functionality for the AULA endpoints needed to gather a parent-facing overview of children, schools, messages, schedules, weekly plans, tasks, and related school information.
- Add a tool contract that returns normalized, LLM-friendly data instead of raw frontend payloads whenever practical.

## Capabilities

### New Capabilities
- `aula-mcp-auth-session`: Handle first-run login, refresh-token based renewal, token persistence, and recovery when the stored session is no longer valid.
- `aula-mcp-overview-tools`: Expose MCP tools that let Claude Cowork query AULA and assemble an overview of information relevant to the user's children in school.

### Modified Capabilities
- None.

## Impact

- New MCP plugin/server code and packaging for Claude Cowork.
- New local credential/session storage for AULA access and refresh tokens.
- New integration logic based on AULA frontend APIs and the authentication flow already proven in the Home Assistant `scaarup/aula` project.
- Security-sensitive handling of MitID-triggered login, token refresh, and session expiration.
