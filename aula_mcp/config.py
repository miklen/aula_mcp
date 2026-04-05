from __future__ import annotations

import os
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STATE_DIR = ROOT_DIR / ".aula-mcp"
FALLBACK_STATE_DIR = ROOT_DIR / ".aula-mcp-state"
DEFAULT_STATE_FILE = DEFAULT_STATE_DIR / "session.json"
LEGACY_TOKENS_FILE = ROOT_DIR / "tokens.json"
CAPTURE_SCRIPT = ROOT_DIR / "aula_oauth_capture.py"
REFRESH_BUFFER_SECONDS = 300
DEFAULT_API_VERSION = 23
MAX_API_VERSION_ATTEMPTS = 20
AULA_API_BASE = "https://www.aula.dk/api/v"
TOKEN_ENDPOINT = "https://login.aula.dk/simplesaml/module.php/oidc/token.php"
CLIENT_ID = "_99949a54b8b65423862aac1bf629599ed64231607a"
AUTHORIZATION_ENDPOINT = "https://login.aula.dk/simplesaml/module.php/oidc/authorize.php"
REDIRECT_URI = "https://app-private.aula.dk"
OAUTH_SCOPE = "aula-sensitive"
MIN_UDDANNELSE_API = "https://api.minuddannelse.net/aula"
MEEBOOK_API = "https://app.meebook.com/aulaapi"
DOCENDO_API = "https://app.docendo.dk/aula/v2"
SYSTEMATIC_API = "https://systematic-momo.dk/api/aula"
EASYIQ_API = "https://api.easyiqcloud.dk/api/aula"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Linux; Android 14; sdk_gphone64_x86_64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/113.0.0.0 Mobile Safari/537.36"
)


def get_state_file() -> Path:
    override = os.environ.get("AULA_MCP_STATE_FILE")
    if override:
        return Path(override).expanduser()
    return _resolve_default_state_file()


def _resolve_default_state_file() -> Path:
    for directory in (DEFAULT_STATE_DIR, FALLBACK_STATE_DIR):
        if _directory_is_writable(directory):
            return directory / "session.json"
    return FALLBACK_STATE_DIR / "session.json"


def _directory_is_writable(directory: Path) -> bool:
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / ".write-test.tmp"
        with probe.open("w", encoding="utf-8") as handle:
            handle.write("ok")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False
