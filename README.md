# Aula MCP

`aula-mcp` is a local Python MCP server and integration toolkit for the Danish AULA platform. It handles authentication, session persistence, data collection, and normalization so AULA data can be queried from MCP clients or reused in local Python code.

The repository includes:

- An MCP server that exposes AULA tools over stdio
- An interactive OAuth/MitID bootstrap flow for capturing reusable credentials
- State management for tokens, cookies, and session recovery
- Client code for AULA and several related provider integrations
- A normalization layer for building a cleaner cross-source overview
- Packaging metadata, tests, and spec history

Use it if you want to:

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

This is a local-first project. There is no hosted service; your MCP client starts the Python process on your machine.

## MCP Tools

- `aula_get_auth_status`
- `aula_begin_authentication`
- `aula_get_overview`
- `aula_get_messages`
- `aula_get_calendar`
- `aula_get_posts`
- `aula_get_thread_messages`

`aula_get_overview` is the broadest entry point. It builds a combined snapshot and returns a normalized structure with children, calendar events, messages, posts, notifications, important dates, birthdays, and selected provider data.

## Attachment Resources

`aula_get_posts` and `aula_get_thread_messages` expose valid file attachments as
descriptors rather than returning Aula's short-lived signed download URLs:

```json
{
  "id": "731",
  "file_name": "weekly-letter.pdf",
  "mime_type": "application/octet-stream",
  "size_bytes": null,
  "resource_uri": "aula://attachments/post/4821/731"
}
```

The MIME type and size are unknown until Aula returns the download response, so
descriptor defaults can be `application/octet-stream` and `null`. Supported
parents are news posts and individual messages in a message thread. Message
resource URIs include thread and message provenance:

```text
aula://attachments/message/{thread_id}/{message_id}/{attachment_id}
```

To read a file, send its descriptor URI through MCP `resources/read`. A
successful response contains the same URI, the detected media type, and a base64
`blob`:

```json
{
  "method": "resources/read",
  "params": {
    "uri": "aula://attachments/post/4821/731"
  }
}
```

Attachments are deliberately not exposed through `resources/list`; discover
them through the relevant post or thread-message tool. Every read re-fetches the
identified parent, verifies that the current user can still access it, confirms
that the attachment belongs to it, and resolves a fresh internal download URL.
Signed upstream URLs are never returned by the MCP server.

Each decoded attachment is limited to **25 MiB**. The server rejects oversized
declared responses and aborts streamed responses that cross the limit. Downloads
must remain on the confirmed HTTPS Aula media host and are held in memory only;
the server does not persist attachment bytes to disk.

Attachment files can contain sensitive information about children, families,
and schools. Reading a resource sends its document content to the connected MCP
client and, depending on that client's configuration, potentially its AI
provider. Only read attachments you intend to share with that client/provider.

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

Not every provider is available for every user. The client checks configured widget IDs from the active AULA profile before calling provider endpoints.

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

## Requirements

- Python 3.11+
- A Chromium-based browser available locally
- Network access to AULA and the integrated provider endpoints

Browser discovery explicitly handles Windows and macOS. Other platforms rely on a compatible browser on `PATH`.

Runtime dependency:

- `websocket-client>=1.8.0`

## Installation

Using `pip`:

```powershell
python -m pip install -e .
```

Or install the runtime dependency directly if you are running from source without packaging:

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

The server speaks MCP over stdio. If you run it directly in a terminal it will sit idle until a client sends JSON-RPC requests.

## MCP Configuration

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

If your Python executable is not available as `python`, change the command accordingly.

## Authentication Model

The repo uses the Aula mobile OAuth/OIDC flow plus captured portal cookies.

Typical flow:

1. Start the server from your MCP client
2. Call `aula_get_auth_status`
3. If reauthentication is required, call `aula_begin_authentication`
4. Complete MitID login in the browser window opened by `aula_oauth_capture.py`
5. Call `aula_get_auth_status` again or retry your data tool

### Why Tokens And Cookies Both Matter

- A refresh token is the durable credential used to mint short-lived access tokens
- Some AULA endpoints still rely on portal cookies such as `PHPSESSID` and `Csrfp-Token`
- Successful AULA requests can return new `Set-Cookie` headers, and those cookies must be persisted
- Message and post access can break if you treat OAuth access tokens as the only required state

That is why the client merges returned cookies back into saved session state.

## Session State And Files

By default, the server stores session state in `.aula-mcp/session.json`.

If that directory is not writable, it falls back to `.aula-mcp-state/session.json`.

You can override the path with:

```powershell
$env:AULA_MCP_STATE_FILE="C:\path\to\session.json"
```

Backward-compatibility behavior:

- If `tokens.json` exists, it can be imported as legacy state
- If `tokens.json` is newer than the active state file, it wins on load
- A successful interactive login also writes `tokens.json`

Files and directories worth knowing:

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

The code is also usable directly from Python, although it is not packaged as a polished public SDK.

Typical direct use:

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

The internal client code is implementation-driven. It is reusable, but it is not versioned like a public SDK.

## Local Development

Run tests with:

```powershell
python -m unittest tests.test_aula_mcp
```

Tests currently cover:

- State file selection and round-tripping
- Legacy token import behavior
- OAuth capture browser selection helpers
- Overview normalization
- Cookie persistence behavior
- Auth refresh retry behavior
- Provider-specific request contracts for some integrations

## Limitations And Assumptions

- AULA endpoints used here are undocumented and may change without notice
- Provider integrations depend on widget configuration in the authenticated AULA account
- Some provider endpoints are best-effort and may fail independently of core AULA auth
- The MCP tool surface is smaller than the full internal client capability
- The server is designed around a guardian-style profile context
- Initial bootstrap still depends on a real browser-based interactive login

## Extending The Repo

To add more MCP tools or expose more of the client surface:

1. Add or expose behavior in [`aula_mcp/client.py`](/c:/Users/mikke/code/aula/aula_mcp/client.py)
2. Decide whether raw output or normalized output is more useful
3. Register a new tool in [`aula_mcp/server.py`](/c:/Users/mikke/code/aula/aula_mcp/server.py)
4. Add tests in [`tests/test_aula_mcp.py`](/c:/Users/mikke/code/aula/tests/test_aula_mcp.py)
5. If you use the existing OpenSpec workflow, update the relevant spec/change artifacts in [`openspec/`](/c:/Users/mikke/code/aula/openspec)

When changing auth behavior, keep these invariants intact:

- OAuth refresh tokens are the durable login path
- Session cookies still need to be persisted after successful API calls
- Message fetching requires the session priming sequence used by the current client
- The server must tolerate `.aula-mcp` not being writable

## Packaging

The repo includes bundle metadata in [`manifest.json`](/c:/Users/mikke/code/aula/manifest.json) for clients that support MCP bundle packaging.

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

This project was developed with inspiration from [`scaarup/aula`](https://github.com/scaarup/aula), which was a useful reference while exploring AULA integration behavior.

## Status

The core auth/session path and main overview-related sources are implemented and tested locally. The project is useful today, but still tied to AULA's undocumented behavior and portal quirks.
