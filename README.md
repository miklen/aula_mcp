# Aula MCP

Local Python MCP server for authenticated AULA access.

This repository also includes a root `manifest.json` for Claude Desktop MCP Bundle packaging.

## Run

```powershell
python -m aula_mcp
```

## MCP config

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

The same config is checked in as `.mcp.json`.
If your machine does not expose Python as `python`, change `command` to the correct local interpreter, for example `python3`.

## Claude Desktop Packaging

For Claude Desktop extension packaging, the repository includes:

- `manifest.json` for MCP Bundle metadata
- `pyproject.toml` for UV-managed Python dependencies

## Authentication flow

1. Call `aula_get_auth_status` to inspect the current session state.
2. If authentication is required, call `aula_begin_authentication`.
3. Complete the MitID flow in the Chromium-based browser window started by `aula_oauth_capture.py`.
4. Retry `aula_get_auth_status` or any data tool.

Session state is stored in `.aula-mcp/session.json` when writable, otherwise in `.aula-mcp-state/session.json`. If no state file exists, the server performs a one-time import from `tokens.json` for backward compatibility.

## Notes

- Interactive bootstrap uses the Aula mobile OAuth/OIDC flow and stores a real `refresh_token`.
- The bootstrap launcher supports local Chromium-based browsers on Windows and macOS, including Chrome, Chromium, Edge, and Brave. It no longer requires Edge specifically.
- Refresh-token renewal uses `https://login.aula.dk/simplesaml/module.php/oidc/token.php`.
- If the stored refresh token is only the `Csrfp-Token` cookie value, the server treats it as unusable and requires a fresh interactive login.
- The AULA endpoints used here are undocumented and may change.

## Verified Invariants

- Do not regress to cookie-only portal capture as the primary auth model. The durable login path is OAuth/OIDC with a stored `refresh_token`.
- Do not regress to stateless Aula API calls after OAuth login. Successful Aula calls mint/update `Set-Cookie` values such as `PHPSESSID` and `Csrfp-Token`, and those cookies must be persisted back into session state.
- Do not simplify `aula_get_messages` down to a direct `messaging.getThreads` call. Live testing showed the session must be primed with `messaging.getFolders` and `messaging.getCommonInboxes` first or Aula can return `403`.
- Do not assume `.aula-mcp` is writable. The server must continue falling back to `.aula-mcp-state/session.json` when the primary directory has incompatible ACLs.
- Core Aula data now verified live: auth status, token refresh, messages, posts, notifications, important dates, birthdays, calendar overview.
- Remaining source-specific failures are outside the core auth fix: some widget integrations still return `400` or invalid-token responses, and `systematic-momo.dk` reminders timed out during testing.
