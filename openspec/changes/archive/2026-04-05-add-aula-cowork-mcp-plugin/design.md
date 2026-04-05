## Context

The current repository already includes local Python scripts that can capture a post-login AULA session, refresh an access token when a refresh token is available, and inject session state into a browser. The target change is to turn that knowledge into an MCP plugin that Claude Cowork can run headlessly for normal API calls while still supporting an interactive MitID flow when a new authenticated session must be established.

Constraints are unusually important here. AULA does not provide an official public API, so the plugin must emulate the same backend usage pattern as the frontend. Authentication ultimately depends on MitID and therefore cannot be fully automated end-to-end without preserving a user-approved session. The Home Assistant `scaarup/aula` project proves that this is workable with guardian MitID login and direct calls into AULA's APIs.

## Goals / Non-Goals

**Goals:**
- Provide an MCP server that Claude Cowork can start and use to fetch AULA data for the user's children.
- Reuse persisted credentials to refresh access tokens automatically whenever a valid refresh token exists.
- Detect missing or expired refresh credentials and switch into a guided MitID authentication flow instead of failing silently.
- Normalize AULA frontend responses into stable, LLM-friendly MCP tool outputs.
- Keep secrets local and limit token exposure to the minimum needed for the plugin to function.

**Non-Goals:**
- Re-implement every feature exposed by AULA or the Home Assistant integration in the first version.
- Bypass MitID or attempt unsupported automation of the human approval step.
- Guarantee long-term compatibility with undocumented AULA endpoints without maintenance.
- Build a general-purpose browser automation framework beyond what is needed for login bootstrap.

## Decisions

### Use a dedicated MCP server layer with separate auth, client, and tool modules
A modular server keeps the security-sensitive auth code isolated from request shaping and tool definitions. The auth layer owns token storage, refresh, and bootstrap; the API client owns AULA HTTP semantics; the MCP layer owns tool schemas and output shaping.

Alternative considered: a single script that both authenticates and serves tools. Rejected because it would make testing and failure handling harder and would couple interactive login behavior to normal tool execution.

### Prefer refresh-token based renewal, with interactive bootstrap only on first use or refresh failure
Normal operation should not require the user to repeat MitID. The plugin should attempt refresh before serving requests and only ask for interactive login when no refresh token exists or the refresh attempt indicates the session has become invalid.

Alternative considered: always relying on captured browser cookies. Rejected because refresh tokens provide a cleaner long-running path when present, while cookie-only sessions are more fragile and harder to reason about.

### Support a local login handoff for MitID bootstrap
When interactive authentication is required, the plugin should open or instruct the user to open a browser session, complete MitID, and then capture the resulting AULA tokens/session for future use. The existing local capture scripts in this repository can either be reused directly or replaced with equivalent library code behind a stable auth interface.

Alternative considered: requiring manual token file editing. Rejected because it is error-prone and makes first-time setup harder than necessary.

### Return normalized overview-oriented data, not raw frontend payloads, from the primary tools
Claude Cowork needs concise and stable objects more than it needs full fidelity of AULA's frontend JSON. The plugin should therefore aggregate and label child-centric information such as schedules, unread messages, weekly plans, tasks, and school context, while still leaving room for a lower-level diagnostic tool if needed.

Alternative considered: exposing one generic request proxy to arbitrary AULA endpoints. Rejected for the main UX because it shifts endpoint discovery and payload interpretation onto the LLM and increases the risk of brittle prompts.

### Persist credentials in a single local state file with explicit metadata
The plugin should store access token, refresh token, expiry timestamps, auth method, and capture metadata in one local file or equivalent secure store so startup checks are deterministic. The state format should support both refresh-token and session-cookie based recovery paths because the bootstrap may not always yield the same artifacts.

Alternative considered: storing only the latest access token in memory. Rejected because it would force frequent reauthentication and break across restarts.

## Risks / Trade-offs

- [Undocumented AULA endpoints may change] -> Mitigation: isolate endpoint mapping in one client module and keep tool outputs decoupled from raw payload shapes.
- [MitID bootstrap may require browser-specific handling] -> Mitigation: keep the bootstrap path narrow and reuse the proven capture approach already present in the repo or the Home Assistant reference.
- [Refresh token capture may not always succeed] -> Mitigation: support a fallback session mode and surface a clear reauthentication prompt when durable refresh is unavailable.
- [Secrets stored locally are sensitive] -> Mitigation: keep storage local, document file permissions, avoid logging raw secrets, and minimize what the MCP layer exposes.
- [LLM consumers may over-query the service] -> Mitigation: design overview tools that answer common needs in few calls and centralize throttling/backoff in the API client.

## Migration Plan

1. Add the MCP plugin scaffold, configuration, and credential store format.
2. Implement auth/session bootstrap against the existing local scripts or an extracted equivalent module.
3. Implement the AULA API client and the first overview-oriented tools.
4. Validate first-run login, token refresh, expired-session recovery, and representative overview queries.
5. Document Claude Cowork plugin setup and how the user completes MitID when prompted.

Rollback is low risk because this is a new capability in a standalone plugin. If the implementation proves unstable, the plugin can be disabled and the stored session file removed without affecting other repo assets.

## Open Questions

- What plugin packaging format does Claude Cowork expect for local MCP integrations in this environment?
- Should the first version include only overview tools, or also one low-level diagnostic/raw endpoint tool for troubleshooting?
- Do we want OS-native secret storage from the start, or is a local state file acceptable for the first implementation?
