# Aula MCP

`aula-mcp` is a local Python MCP server for reading data from the Danish AULA platform with a real authenticated guardian session.

This repo is broader than a single Claude Desktop integration. It contains:

- The MCP server itself
- The interactive OAuth/MitID bootstrap flow used to capture durable session credentials
- Session/state persistence logic
- A normalized overview layer that merges several AULA-adjacent provider feeds
- Packaging metadata for MCP bundle style clients
- Tests and OpenSpec change history

It is useful if you want to:

- Plug AULA into an MCP-compatible client
- Reuse the auth/session code for your own scripts or tools
- Inspect how AULA and related providers are queried
- Extend the server with more tools or normalized outputs

## What This Repo Does

At runtime, the server:

1. Loads saved auth state from disk
2. Reuses a stored OAuth refresh token when possible
3. Falls back to a cookie-backed session mode when that is all that exists
4. Calls AULA APIs and selected widget/provider APIs
5. Persists any new cookies returned by AULA so later requests keep working
6. Returns JSON payloads over stdio using the MCP JSON-RPC protocol

The project is intentionally local-first. It does not run a hosted service. Your MCP client starts the Python process on your machine.

## Current MCP Tools

The server currently exposes these MCP tools:

- `aula_get_auth_status`
- `aula_begin_authentication`
- `aula_get_overview`
- `aula_get_messages`
- `aula_get_calendar`
- `aula_get_posts`
- `aula_get_thread_messages`

The overview tool is the broadest entry point. It builds a combined snapshot and normalizes it into a simpler structure with children, calendar events, messages, posts, notifications, important dates, birthdays, and selected provider-specific data.

## Data Sources In Scope

Direct AULA API coverage includes:

- Auth/session status
- Profile discovery and profile context
- Daily child overview
- Message threads
- Thread messages
- Calendar events
- Posts
- Notifications
- Important dates
- Birthday events

Widget/provider integrations currently implemented in the client:

- MinUddannelse week plans
- MinUddannelse tasks
- Huskelisten reminders
- Meebook week plans
- Meebook books
- Meebook notifications
- EasyIQ week plan
- EasyIQ links
- Docendo week plan

Important detail: not every provider is available for every user. The client checks configured widget IDs from the active AULA profile before calling several provider endpoints.

## Repo Layout

- [`aula_mcp/server.py`](/c:/Users/mikke/code/aula/aula_mcp/server.py) defines the MCP server, tool list, and JSON-RPC handling.
- [`aula_mcp/client.py`](/c:/Users/mikke/code/aula/aula_mcp/client.py) contains the AULA and widget/provider HTTP client logic.
- [`aula_mcp/auth.py`](/c:/Users/mikke/code/aula/aula_mcp/auth.py) manages token refresh, auth readiness checks, and interactive login launch.
- [`aula_mcp/state.py`](/c:/Users/mikke/code/aula/aula_mcp/state.py) loads and saves session state.
- [`aula_mcp/normalize.py`](/c:/Users/mikke/code/aula/aula_mcp/normalize.py) converts the raw overview snapshot into a more usable structure.
- [`aula_oauth_capture.py`](/c:/Users/mikke/code/aula/aula_oauth_capture.py) launches a browser, completes the OAuth flow, and stores tokens/cookies.
- [`tests/test_aula_mcp.py`](/c:/Users/mikke/code/aula/tests/test_aula_mcp.py) covers state handling, auth helpers, normalization, and client behavior.
- [`manifest.json`](/c:/Users/mikke/code/aula/manifest.json) is bundle metadata for MCP packaging.
- [`pyproject.toml`](/c:/Users/mikke/code/aula/pyproject.toml) defines the Python package and dependencies.
- [`openspec/`](/c:/Users/mikke/code/aula/openspec) stores design/spec history for implemented changes.

There are also several JSON capture/debug artifacts in the repo root such as `overview_requests.json` and `aula_sniff_results.json`. Treat them as implementation artifacts, not public API contracts.

## Requirements

- Python 3.11+
- A Chromium-based browser available locally
  - Windows and macOS are explicitly accounted for in browser discovery
  - Other platforms rely on a browser being discoverable on `PATH`
- Network access to AULA and the integrated provider endpoints

Python dependency:

- `websocket-client>=1.8.0`

## Installation

Using `pip`:

```powershell
python -m pip install -e .
```

Or install just the required dependency manually if you are running from source without packaging:

```powershell
python -m pip install websocket-client
```

## Run The Server

```powershell
python -m aula_mcp
```

Or, after installation:

```powershell
aula-mcp
```

The server speaks MCP over stdio. Running it directly in a terminal will appear mostly idle until a client sends JSON-RPC requests.

## MCP Client Configuration

The checked-in [`.mcp.json`](/c:/Users/mikke/code/aula/.mcp.json) contains a minimal config:

```json
{
  "mcpServers": {
    "aula": {
      "command": "python",
      "args": ["-m", "aula_mcp"],
      "cwd": "."
    }
  }
}
```

If your Python executable is not available as `python`, change the command to the correct interpreter path.

## Authentication Model

This repo uses the Aula mobile OAuth/OIDC flow plus captured portal cookies.

The intended flow is:

1. Start the server from your MCP client
2. Call `aula_get_auth_status`
3. If reauthentication is required, call `aula_begin_authentication`
4. Complete MitID login in the browser window opened by `aula_oauth_capture.py`
5. Call `aula_get_auth_status` again or retry your data tool

### Why both tokens and cookies matter

This is one of the key implementation details in the repo.

- A refresh token is the durable credential used to mint short-lived access tokens
- Some AULA endpoints still rely on portal cookies such as `PHPSESSID` and `Csrfp-Token`
- Successful AULA requests can return new `Set-Cookie` headers, and those cookies must be persisted
- Message and post access can break if you treat OAuth access tokens as the only required state

This is why the client merges returned cookies back into saved session state.

## Session State And Files

By default, the server stores session state in:

- `.aula-mcp/session.json`

If that directory is not writable, it falls back to:

- `.aula-mcp-state/session.json`

You can override the path with:

```powershell
$env:AULA_MCP_STATE_FILE="C:\path\to\session.json"
```

Backward compatibility behavior:

- If `tokens.json` exists, it can be imported as legacy state
- If `tokens.json` is newer than the active state file, it wins on load
- A successful interactive login also writes `tokens.json`

Files/directories you should understand before using this repo:

- `.aula-mcp/` and `.aula-mcp-state/` contain real session data
- `tokens.json` may contain live tokens and cookies
- `.aula-oauth-capture-profile` in your home directory is the temporary browser profile used for capture

Do not commit live credentials from these files.

## Browser Bootstrap Details

[`aula_oauth_capture.py`](/c:/Users/mikke/code/aula/aula_oauth_capture.py) launches a Chromium-based browser with remote debugging enabled, waits for the AULA OAuth redirect, exchanges the authorization code for tokens, captures relevant cookies, and writes state to disk.

Supported browser detection currently prefers:

- Microsoft Edge
- Google Chrome
- Chromium
- Brave

If browser discovery fails, update the script or ensure the browser binary is available on `PATH`.

## Using The Python Code Outside MCP

This repo is also usable as a plain Python library, even though it is not polished as a general-purpose SDK.

Examples of direct use:

- Use `AuthManager` to inspect or refresh saved auth state
- Use `AulaClient` to call AULA endpoints directly
- Use `normalize_overview` to turn a raw overview snapshot into a simpler structure

Minimal example:

```python
from aula_mcp.client import AulaClient
from aula_mcp.normalize import normalize_overview

client = AulaClient()
snapshot = client.build_overview_snapshot(days_ahead=14)
overview = normalize_overview(snapshot)

print(overview["messages"]["unread_threads"])
```

Be aware that the internal client code is implementation-driven. Function names and output details are more stable than one-off experiments, but this repo is not yet versioned like a public SDK.

## Local Development

Run tests with:

```powershell
python -m unittest tests.test_aula_mcp
```

Areas already covered by tests include:

- State file selection and round-tripping
- Legacy token import behavior
- OAuth capture browser selection helpers
- Overview normalization
- Cookie persistence behavior
- Auth refresh retry behavior
- Provider-specific request contracts for some integrations

## Limitations And Assumptions

- AULA endpoints used here are undocumented and may change without notice.
- Provider integrations depend on widget configuration in the authenticated AULA account.
- Some provider endpoints are best-effort and may fail independently of core AULA auth.
- The current MCP tool surface is smaller than the full internal client capability.
- The server is designed around a guardian-style profile context.
- The project currently depends on real browser-based interactive login for initial bootstrap.

## Extending The Repo

If you want to add more MCP tools or reuse more of the client surface:

1. Add or expose behavior in [`aula_mcp/client.py`](/c:/Users/mikke/code/aula/aula_mcp/client.py)
2. Decide whether raw output or normalized output is more useful
3. Register a new tool in [`aula_mcp/server.py`](/c:/Users/mikke/code/aula/aula_mcp/server.py)
4. Add tests in [`tests/test_aula_mcp.py`](/c:/Users/mikke/code/aula/tests/test_aula_mcp.py)
5. If you use the existing OpenSpec workflow, update the relevant spec/change artifacts in [`openspec/`](/c:/Users/mikke/code/aula/openspec)

When changing auth behavior, be careful not to regress these repo invariants:

- OAuth refresh tokens are the durable login path
- Session cookies still need to be persisted after successful API calls
- Message fetching requires the session priming sequence used by the current client
- The server must tolerate `.aula-mcp` not being writable

## Packaging

The repo includes bundle metadata in [`manifest.json`](/c:/Users/mikke/code/aula/manifest.json) for clients that understand MCP bundle packaging.

Notable packaging facts:

- Package name: `aula-mcp`
- Python runtime: `>=3.11`
- Entry point: `aula_mcp/__main__.py`
- Windows override uses `python`
- Non-Windows default uses `python3`

## Security Notes

- This repo handles real school-related session data and tokens
- Session files and `tokens.json` should be treated as secrets
- The interactive browser profile may contain sensitive session material
- Review `.gitignore` and your local workflow before capturing credentials

## Acknowledgment

This project was developed with inspiration from [`scaarup/aula`](https://github.com/scaarup/aula), which was useful as a reference point while exploring AULA integration behavior.

## Status

The core auth/session path and main overview-related sources are implemented and tested locally. This repo is in the useful-but-experimental category: practical enough to run and extend, but still tightly coupled to AULA's undocumented behavior and real-world portal quirks.
