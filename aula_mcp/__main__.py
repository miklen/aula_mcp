from __future__ import annotations

import sys

from .server import McpServer


def _configure_stdio_utf8() -> None:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


def main() -> None:
    _configure_stdio_utf8()
    McpServer().serve_stdio()


if __name__ == "__main__":
    main()
