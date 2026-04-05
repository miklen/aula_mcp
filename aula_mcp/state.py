from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import LEGACY_TOKENS_FILE, get_state_file

CSRF_COOKIE_NAME = "Csrfp-Token"


@dataclass
class AulaState:
    auth_method: str = "unknown"
    access_token: str = ""
    refresh_token: str = ""
    expires_at: float = 0.0
    expires_in: int = 0
    captured_at: str = ""
    last_refreshed: str = ""
    cookies: list[dict[str, Any]] = field(default_factory=list)
    local_storage: dict[str, Any] = field(default_factory=dict)
    reauth_required: bool = False
    last_error: str = ""
    bootstrap_in_progress: bool = False
    bootstrap_started_at: str = ""
    source: str = "state"

    @property
    def has_session_cookies(self) -> bool:
        return any(cookie.get("name") == "PHPSESSID" for cookie in self.cookies)

    @property
    def csrf_cookie_value(self) -> str:
        for cookie in self.cookies:
            if cookie.get("name") == CSRF_COOKIE_NAME:
                return str(cookie.get("value", ""))
        return ""

    @property
    def usable_refresh_token(self) -> bool:
        token = (self.refresh_token or "").strip()
        return bool(token) and token != self.csrf_cookie_value

    @property
    def access_token_present(self) -> bool:
        return bool((self.access_token or "").strip())

    def detect_auth_method(self) -> str:
        # Always re-derive from actual credentials — never rely on a cached value.
        # This ensures that after a new portal-flow capture (which has no access_token),
        # the method correctly switches to "session" rather than staying "oauth".
        if self.usable_refresh_token or self.access_token_present:
            self.auth_method = "oauth"
        elif self.has_session_cookies:
            self.auth_method = "session"
        else:
            self.auth_method = "unknown"
        return self.auth_method

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["auth_method"] = self.detect_auth_method()
        return data

    def redacted_summary(self) -> dict[str, Any]:
        def redact(value: str) -> str:
            if not value:
                return ""
            if len(value) <= 8:
                return "***"
            return f"{value[:4]}...{value[-4:]}"

        return {
            "auth_method": self.detect_auth_method(),
            "access_token": redact(self.access_token),
            "refresh_token": redact(self.refresh_token),
            "expires_at": self.expires_at,
            "captured_at": self.captured_at,
            "last_refreshed": self.last_refreshed,
            "cookie_count": len(self.cookies),
            "has_session_cookies": self.has_session_cookies,
            "reauth_required": self.reauth_required,
            "last_error": self.last_error,
            "bootstrap_in_progress": self.bootstrap_in_progress,
            "source": self.source,
        }


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _state_from_dict(data: dict[str, Any], source: str) -> AulaState:
    state = AulaState(
        auth_method=str(data.get("auth_method", "unknown") or "unknown"),
        access_token=str(data.get("access_token", "") or ""),
        refresh_token=str(data.get("refresh_token", "") or ""),
        expires_at=float(data.get("expires_at", 0) or 0),
        expires_in=int(data.get("expires_in", 0) or 0),
        captured_at=str(data.get("captured_at", "") or ""),
        last_refreshed=str(data.get("last_refreshed", "") or ""),
        cookies=list(data.get("cookies", []) or []),
        local_storage=dict(data.get("local_storage", {}) or {}),
        reauth_required=bool(data.get("reauth_required", False)),
        last_error=str(data.get("last_error", "") or ""),
        bootstrap_in_progress=bool(data.get("bootstrap_in_progress", False)),
        bootstrap_started_at=str(data.get("bootstrap_started_at", "") or ""),
        source=source,
    )
    state.detect_auth_method()
    return state


def _read_state_file(path: Path, source: str) -> AulaState | None:
    try:
        return _state_from_dict(json.loads(path.read_text(encoding="utf-8")), source)
    except (json.JSONDecodeError, OSError, ValueError):
        return None


def load_state(state_file: Path | None = None) -> AulaState:
    path = state_file or get_state_file()
    if path.exists():
        if LEGACY_TOKENS_FILE.exists() and LEGACY_TOKENS_FILE.stat().st_mtime > path.stat().st_mtime:
            state = _read_state_file(LEGACY_TOKENS_FILE, "legacy")
            if state is not None:
                return state
        state = _read_state_file(path, "state")
        if state is not None:
            return state
    if LEGACY_TOKENS_FILE.exists():
        state = _read_state_file(LEGACY_TOKENS_FILE, "legacy")
        if state is not None:
            return state
    return AulaState(source="empty")


def save_state(state: AulaState, state_file: Path | None = None) -> Path:
    path = state_file or get_state_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    if not state.captured_at:
        state.captured_at = _now_iso()
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
    return path
