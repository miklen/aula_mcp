"""
aula_oauth_capture.py - Capture a durable Aula OAuth refresh token.

This script launches a local Chromium-based browser on a temporary profile, opens the Aula mobile OAuth
authorization flow, waits for the user to complete MitID, then intercepts the
OAuth callback and exchanges the code for an access_token + refresh_token.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import PurePosixPath, PureWindowsPath
from pathlib import Path
from typing import Any

from aula_mcp.config import (
    AUTHORIZATION_ENDPOINT,
    CLIENT_ID,
    DEFAULT_USER_AGENT,
    OAUTH_SCOPE,
    REDIRECT_URI,
    TOKEN_ENDPOINT,
    get_state_file,
)
from aula_mcp.state import AulaState, save_state

ROOT = Path(__file__).parent
LEGACY_TOKENS_FILE = ROOT / "tokens.json"
DEBUG_PORT = 9223
LOGIN_TIMEOUT_SECONDS = 600
AULA_DOMAINS = ["aula.dk", "unilogin.dk", "nemlog-in.mitid.dk", "broker.unilogin.dk"]

EDGE_PATHS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

WINDOWS_BROWSER_CANDIDATES = [
    ("Microsoft Edge", EDGE_PATHS[0]),
    ("Microsoft Edge", EDGE_PATHS[1]),
    ("Google Chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    ("Google Chrome", r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ("Chromium", r"C:\Program Files\Chromium\Application\chrome.exe"),
    ("Brave", r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"),
]

MACOS_BROWSER_CANDIDATES = [
    ("Microsoft Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ("Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ("Chromium", "/Applications/Chromium.app/Contents/MacOS/Chromium"),
    ("Brave", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
]

PATH_BROWSER_CANDIDATES = [
    ("Microsoft Edge", "msedge"),
    ("Google Chrome", "google-chrome"),
    ("Google Chrome", "chrome"),
    ("Chromium", "chromium"),
    ("Chromium", "chromium-browser"),
    ("Brave", "brave"),
    ("Brave", "brave-browser"),
]


def _browser_candidates() -> list[tuple[str, str]]:
    if sys.platform == "win32":
        return WINDOWS_BROWSER_CANDIDATES + PATH_BROWSER_CANDIDATES
    if sys.platform == "darwin":
        return MACOS_BROWSER_CANDIDATES + PATH_BROWSER_CANDIDATES
    return PATH_BROWSER_CANDIDATES


def _candidate_is_absolute(candidate: str) -> bool:
    return PureWindowsPath(candidate).is_absolute() or PurePosixPath(candidate).is_absolute()


def find_browser() -> tuple[str, str]:
    for browser_name, candidate in _browser_candidates():
        if _candidate_is_absolute(candidate):
            if os.path.exists(candidate):
                return browser_name, candidate
            continue
        resolved = shutil.which(candidate)
        if resolved:
            return browser_name, resolved
    searched = ", ".join(name for name, _ in _browser_candidates())
    raise RuntimeError(
        "Could not find a supported Chromium-based browser. "
        f"Tried: {searched}. Install Chrome/Chromium/Edge/Brave or update browser detection."
    )


def _urlsafe_b64(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")


def generate_pkce() -> tuple[str, str, str]:
    code_verifier = _urlsafe_b64(secrets.token_bytes(32))
    challenge = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = _urlsafe_b64(challenge)
    state = _urlsafe_b64(secrets.token_bytes(16))
    return code_verifier, code_challenge, state


def build_authorize_url(code_challenge: str, state: str) -> str:
    query = urllib.parse.urlencode(
        {
            "response_type": "code",
            "client_id": CLIENT_ID,
            "scope": OAUTH_SCOPE,
            "redirect_uri": REDIRECT_URI,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{AUTHORIZATION_ENDPOINT}?{query}"


def _profile_dir() -> Path:
    return Path.home() / ".aula-oauth-capture-profile"


def start_browser(start_url: str) -> subprocess.Popen[bytes]:
    browser_name, browser_path = find_browser()
    profile_dir = str(_profile_dir())
    print(f"Starting {browser_name} on debug port {DEBUG_PORT}...")
    return subprocess.Popen(
        [
            browser_path,
            f"--remote-debugging-port={DEBUG_PORT}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            "--disable-extensions",
            "--disable-background-networking",
            "--remote-allow-origins=*",
            "--new-window",
            start_url,
        ]
    )


def wait_for_cdp(timeout: int = 20) -> list[dict[str, Any]]:
    for _ in range(timeout * 2):
        try:
            conn = http.client.HTTPConnection("localhost", DEBUG_PORT, timeout=2)
            conn.request("GET", "/json/list")
            resp = conn.getresponse()
            if resp.status == 200:
                targets = json.loads(resp.read())
                pages = [target for target in targets if target.get("type") == "page"]
                if pages:
                    return pages
        except Exception:
            pass
        time.sleep(0.5)
    return []


def get_ws_url(targets: list[dict[str, Any]], preferred_url: str | None = None) -> str | None:
    if preferred_url:
        for target in targets:
            if target.get("url") == preferred_url:
                return target.get("webSocketDebuggerUrl")
        for target in targets:
            url = target.get("url", "")
            if url.startswith(AUTHORIZATION_ENDPOINT):
                return target.get("webSocketDebuggerUrl")
    for target in targets:
        url = target.get("url", "").lower()
        if "aula" in url or "login" in url or "mitid" in url:
            return target.get("webSocketDebuggerUrl")
    for target in targets:
        if target.get("type") == "page":
            return target.get("webSocketDebuggerUrl")
    return None


class CDPSession:
    def __init__(self, ws_url: str):
        try:
            import websocket  # type: ignore
        except ImportError as exc:
            raise RuntimeError(
                "Missing dependency: websocket-client. Install it with "
                f"'{sys.executable} -m pip install websocket-client'."
            ) from exc
        self.ws = websocket.create_connection(ws_url, timeout=5)
        self._id = 0

    def _next_id(self) -> int:
        self._id += 1
        return self._id

    def send(self, method: str, params: dict | None = None) -> int:
        cid = self._next_id()
        self.ws.send(json.dumps({"id": cid, "method": method, "params": params or {}}))
        return cid

    def recv(self, timeout: float = 3.0) -> dict | None:
        self.ws.settimeout(timeout)
        try:
            return json.loads(self.ws.recv())
        except websocket.WebSocketTimeoutException:
            return None
        except Exception:
            return None

    def command(self, method: str, params: dict | None = None, timeout: float = 10.0) -> dict:
        cid = self.send(method, params)
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self.recv(timeout=min(2.0, max(0.1, deadline - time.time())))
            if msg and msg.get("id") == cid:
                return msg.get("result", {})
        return {}

    def get_current_url(self) -> str:
        result = self.command(
            "Runtime.evaluate",
            {"expression": "window.location.href", "returnByValue": True},
        )
        return (result.get("result") or {}).get("value", "") or ""

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def wait_for_callback(cdp: CDPSession, expected_state: str, timeout: int = LOGIN_TIMEOUT_SECONDS) -> str:
    print(f"Waiting up to {timeout // 60} minutes for MitID login to complete...")
    print("Complete the login in the browser window that opened.")
    print()
    deadline = time.time() + timeout
    last_url = ""
    while time.time() < deadline:
        time.sleep(2)
        url = cdp.get_current_url()
        if not url:
            continue
        if url != last_url:
            print(f"  [->] {url[:120]}")
            last_url = url
        if not url.startswith(REDIRECT_URI):
            continue
        parsed = urllib.parse.urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        if "error" in query:
            error = query.get("error", ["unknown_error"])[0]
            detail = query.get("error_description", [""])[0]
            raise RuntimeError(f"OAuth redirect returned {error}: {detail}")
        if query.get("state", [""])[0] != expected_state:
            raise RuntimeError("OAuth state mismatch in redirect callback.")
        code = query.get("code", [""])[0]
        if code:
            return code
    raise TimeoutError("Login not completed within timeout.")


def exchange_code_for_tokens(code: str, code_verifier: str) -> dict:
    payload = urllib.parse.urlencode(
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": CLIENT_ID,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": code_verifier,
        }
    ).encode("utf-8")
    request = urllib.request.Request(TOKEN_ENDPOINT, data=payload, method="POST")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    request.add_header("Accept", "application/json")
    request.add_header("User-Agent", DEFAULT_USER_AGENT)
    with urllib.request.urlopen(request, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def capture_aula_cookies(cdp: CDPSession) -> list[dict]:
    cookie_result = cdp.command("Network.getAllCookies", timeout=10.0)
    all_cookies = cookie_result.get("cookies", [])
    return [cookie for cookie in all_cookies if any(domain in cookie.get("domain", "") for domain in AULA_DOMAINS)]


def persist_tokens(result: dict, cookies: list[dict]) -> None:
    refresh_token = str(result.get("refresh_token", "") or "")
    access_token = str(result.get("access_token", "") or "")
    if not refresh_token or not access_token:
        raise RuntimeError(f"Token exchange did not return the expected tokens: {result}")

    expires_in = int(result.get("expires_in", 3600) or 3600)
    captured_at = time.strftime("%Y-%m-%dT%H:%M:%S")
    state = AulaState(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=expires_in,
        expires_at=time.time() + expires_in,
        captured_at=captured_at,
        last_refreshed=captured_at,
        cookies=cookies,
        local_storage={},
        reauth_required=False,
        last_error="",
        bootstrap_in_progress=False,
        bootstrap_started_at="",
    )
    save_state(state, get_state_file())
    LEGACY_TOKENS_FILE.write_text(json.dumps(state.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    print("=" * 60)
    print("  Aula OAuth Capture")
    print("=" * 60)
    print()

    code_verifier, code_challenge, state = generate_pkce()
    authorize_url = build_authorize_url(code_challenge, state)

    proc = start_browser(authorize_url)
    time.sleep(3)

    targets = wait_for_cdp(timeout=20)
    ws_url = get_ws_url(targets, preferred_url=authorize_url)
    if not ws_url:
        print("ERROR: Could not connect to the browser debugging session. Try closing existing browser windows first.")
        proc.terminate()
        sys.exit(1)

    cdp = CDPSession(ws_url)
    cdp.command("Runtime.enable")
    cdp.command("Network.enable")

    try:
        code = wait_for_callback(cdp, state)
        cookies = capture_aula_cookies(cdp)
        result = exchange_code_for_tokens(code, code_verifier)
        persist_tokens(result, cookies)
    except Exception as exc:
        print(f"ERROR: {exc}")
        cdp.close()
        proc.terminate()
        sys.exit(1)

    cdp.close()
    try:
        proc.terminate()
    except Exception:
        pass

    print()
    print("=" * 60)
    print(f"  Session saved to: {get_state_file()}")
    print("  refresh_token:   captured")
    print("  access_token:    captured")
    print(f"  cookies total:   {len(cookies)}")
    print("=" * 60)
    print()
    print("SUCCESS! The MCP server can now mint fresh short-lived tokens without another login.")


if __name__ == "__main__":
    main()
