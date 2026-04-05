from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import CAPTURE_SCRIPT, CLIENT_ID, REFRESH_BUFFER_SECONDS, TOKEN_ENDPOINT, get_state_file
from .state import AulaState, load_state, save_state


class AuthRequiredError(RuntimeError):
    pass


@dataclass
class AuthStatus:
    ok: bool
    state: AulaState
    message: str
    action_required: bool = False


class AuthManager:
    def __init__(self, state_file: Path | None = None):
        self.state_file = state_file or get_state_file()

    def load(self) -> AulaState:
        state = load_state(self.state_file)
        if state.source == "legacy":
            state.bootstrap_in_progress = False
            state.reauth_required = False
            state.last_error = ""
            save_state(state, self.state_file)
            state.source = "state"
        return state

    def save(self, state: AulaState) -> AulaState:
        save_state(state, self.state_file)
        return state

    def is_access_token_valid(self, state: AulaState) -> bool:
        return bool(
            state.access_token_present
            and state.expires_at
            and datetime.now(timezone.utc).timestamp() < (state.expires_at - REFRESH_BUFFER_SECONDS)
        )

    def ensure_ready(self) -> AuthStatus:
        state = self.load()
        state.detect_auth_method()

        if self.is_access_token_valid(state) and not state.reauth_required:
            return AuthStatus(True, state, "Using stored access token.")

        if state.usable_refresh_token and not state.reauth_required:
            refreshed = self.refresh_access_token(state)
            return AuthStatus(True, refreshed, "Refreshed access token.")

        if state.access_token_present and not state.reauth_required:
            return AuthStatus(True, state, "Using existing access token without refresh token.")

        # Session-cookie mode: proceed when session cookies are present and auth has not been
        # explicitly invalidated.  No access token is needed; the client injects cookies directly.
        if state.auth_method == "session" and state.has_session_cookies and not state.reauth_required:
            return AuthStatus(True, state, "Using session cookies.")

        state.reauth_required = True
        if not state.last_error:
            state.last_error = "Interactive MitID authentication is required."
        self.save(state)
        return AuthStatus(False, state, state.last_error, action_required=True)

    def refresh_access_token(self, state: AulaState) -> AulaState:
        payload = urllib.parse.urlencode(
            {
                "grant_type": "refresh_token",
                "refresh_token": state.refresh_token,
                "client_id": CLIENT_ID,
            }
        ).encode("utf-8")
        request = urllib.request.Request(TOKEN_ENDPOINT, data=payload, method="POST")
        request.add_header("Content-Type", "application/x-www-form-urlencoded")
        request.add_header("Accept", "application/json")
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            state.reauth_required = True
            state.last_error = f"Refresh token rejected: HTTP {exc.code} {body[:200]}"
            self.save(state)
            raise AuthRequiredError(state.last_error) from exc
        except Exception as exc:
            state.last_error = f"Refresh attempt failed: {exc}"
            self.save(state)
            raise

        if "access_token" not in result:
            state.reauth_required = True
            state.last_error = f"Refresh response did not contain an access token: {result}"
            self.save(state)
            raise AuthRequiredError(state.last_error)

        state.access_token = str(result.get("access_token", ""))
        if result.get("refresh_token"):
            state.refresh_token = str(result["refresh_token"])
        expires_in = int(result.get("expires_in", 3600))
        state.expires_in = expires_in
        state.expires_at = datetime.now(timezone.utc).timestamp() + expires_in
        state.last_refreshed = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        state.reauth_required = False
        state.last_error = ""
        state.detect_auth_method()
        return self.save(state)

    def begin_interactive_login(self) -> dict[str, Any]:
        state = self.load()
        if not CAPTURE_SCRIPT.exists():
            raise FileNotFoundError(f"Capture script not found: {CAPTURE_SCRIPT}")

        env = dict(os.environ)
        env["AULA_MCP_STATE_FILE"] = str(self.state_file)
        subprocess.Popen([sys.executable, str(CAPTURE_SCRIPT)], cwd=str(CAPTURE_SCRIPT.parent), env=env)
        state.bootstrap_in_progress = True
        state.bootstrap_started_at = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        state.last_error = ""
        self.save(state)
        return {
            "status": "started",
            "message": "Opened interactive Aula OAuth bootstrap in a separate process. Complete the login flow in the browser window, then call aula_get_auth_status or retry your data tool.",
            "state_file": str(self.state_file),
            "capture_script": str(CAPTURE_SCRIPT),
        }

    def get_status(self) -> dict[str, Any]:
        ready = False
        state = None
        try:
            status = self.ensure_ready()
            ready = status.ok
            state = status.state
        except Exception:
            ready = False
        if state is None:
            state = self.load()
        return {
            "ready": ready,
            "summary": state.redacted_summary(),
            "state_file": str(self.state_file),
        }
