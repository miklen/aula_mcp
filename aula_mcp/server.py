from __future__ import annotations

import base64
import json
import sys
from typing import Any

from .attachments import decorate_post, decorate_thread_messages, parse_attachment_uri
from .auth import AuthManager, AuthRequiredError
from .client import (
    AttachmentNotFoundError,
    AttachmentTooLargeError,
    AttachmentUnavailableError,
    AulaApiError,
    AulaClient,
    UnsafeAttachmentUrlError,
)
from .normalize import normalize_overview

SERVER_INFO = {"name": "aula-mcp", "version": "0.1.0"}
PROTOCOL_VERSION = "2024-11-05"


class McpServer:
    def __init__(self):
        self.auth = AuthManager()
        self.client = AulaClient(self.auth)

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "aula_get_auth_status",
                "description": "Return current AULA authentication/session status and whether reauthentication is required.",
                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            },
            {
                "name": "aula_begin_authentication",
                "description": "Start an interactive MitID bootstrap by launching the local capture flow in a separate process.",
                "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
            },
            {
                "name": "aula_get_overview",
                "description": "Return a normalized overview of children, messages, schedules, and weekly plans from AULA.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "days_ahead": {"type": "integer", "minimum": 1, "maximum": 60, "default": 14}
                    },
                    "additionalProperties": False,
                },
            },
            {
                "name": "aula_get_messages",
                "description": "Return recent AULA message threads.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "page": {"type": "integer", "minimum": 0, "default": 0},
                        "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 25}
                    },
                    "additionalProperties": False,
                },
            },
            {
                "name": "aula_get_calendar",
                "description": "Return the next calendar events included in the overview window.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "days_ahead": {"type": "integer", "minimum": 1, "maximum": 60, "default": 14}
                    },
                    "additionalProperties": False,
                },
            },
            {
                "name": "aula_get_posts",
                "description": "Fetch school/institution posts and announcements from AULA with pagination support.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 10},
                        "index": {"type": "integer", "minimum": 0, "default": 0},
                    },
                    "additionalProperties": False,
                },
            },
            {
                "name": "aula_get_thread_messages",
                "description": "Return the full message content of a specific AULA thread. Use the thread id from aula_get_messages or aula_get_overview.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "thread_id": {"type": ["string", "integer"]},
                        "page": {"type": "integer", "minimum": 0, "default": 0},
                        "page_size": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
                    },
                    "required": ["thread_id"],
                    "additionalProperties": False,
                },
            },
        ]

    def _tool_result(self, payload: Any, *, is_error: bool = False) -> dict[str, Any]:
        return {
            "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False, indent=2)}],
            "isError": is_error,
        }

    def _read_resource(self, uri: Any) -> dict[str, Any]:
        resource = parse_attachment_uri(uri)
        downloaded = self.client.download_attachment(resource)
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": downloaded.mime_type,
                    "blob": base64.b64encode(downloaded.content).decode("ascii"),
                }
            ]
        }

    def _resource_error(self, request_id: Any, error: Exception) -> dict[str, Any]:
        data = None
        if isinstance(error, ValueError):
            code = -32602
            message = "Invalid attachment resource URI."
        elif isinstance(error, AuthRequiredError):
            code = -32001
            message = "AULA authentication is required; reauthentication is required."
            data = {
                "reauth_required": True,
                "hint": "Call aula_begin_authentication, complete MitID, then retry.",
            }
        elif isinstance(error, AttachmentNotFoundError):
            code = -32002
            message = "Attachment resource not found."
        elif isinstance(error, UnsafeAttachmentUrlError):
            code = -32003
            message = "Attachment download target is not trusted."
        elif isinstance(error, AttachmentTooLargeError):
            code = -32004
            message = "Attachment exceeds the 25 MiB limit."
        else:
            code = -32005
            message = "Attachment resource is unavailable."
        payload: dict[str, Any] = {"code": code, "message": message}
        if data is not None:
            payload["data"] = data
        return {"jsonrpc": "2.0", "id": request_id, "error": payload}

    def call_tool(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        args = arguments or {}
        try:
            if name == "aula_get_auth_status":
                return self._tool_result(self.auth.get_status())
            if name == "aula_begin_authentication":
                return self._tool_result(self.auth.begin_interactive_login())
            if name == "aula_get_overview":
                days_ahead = int(args.get("days_ahead", 14))
                snapshot = self.client.build_overview_snapshot(days_ahead=days_ahead)
                return self._tool_result(normalize_overview(snapshot))
            if name == "aula_get_messages":
                page = int(args.get("page", 0))
                page_size = int(args.get("page_size", 25))
                return self._tool_result(self.client.get_threads(page=page, page_size=page_size))
            if name == "aula_get_calendar":
                days_ahead = int(args.get("days_ahead", 14))
                snapshot = self.client.build_overview_snapshot(days_ahead=days_ahead)
                return self._tool_result({"calendar": snapshot.get("calendar", []), "generated_at": snapshot.get("generated_at")})
            if name == "aula_get_posts":
                limit = int(args.get("limit", 10))
                index = int(args.get("index", 0))
                posts = self.client.get_posts(limit=limit, index=index)
                return self._tool_result([
                    decorate_post(post) if isinstance(post, dict) else post
                    for post in posts
                ])
            if name == "aula_get_thread_messages":
                thread_id = args.get("thread_id")
                page = int(args.get("page", 0))
                page_size = int(args.get("page_size", 50))
                messages = self.client.get_thread_messages(
                    thread_id,
                    page=page,
                    page_size=page_size,
                )
                return self._tool_result(
                    decorate_thread_messages(messages, thread_id=thread_id)
                )
            return self._tool_result({"error": f"Unknown tool: {name}"}, is_error=True)
        except AuthRequiredError as exc:
            return self._tool_result(
                {
                    "error": str(exc),
                    "reauth_required": True,
                    "hint": "Call aula_begin_authentication, complete MitID in the browser, then retry.",
                },
                is_error=True,
            )
        except AulaApiError as exc:
            return self._tool_result({"error": str(exc)}, is_error=True)
        except Exception as exc:
            print(f"[aula-mcp] unhandled error in tool {name!r}: {exc}", file=sys.stderr)
            return self._tool_result({"error": "Internal server error."}, is_error=True)

    def handle_request(self, request: dict[str, Any]) -> dict[str, Any] | None:
        method = request.get("method")
        request_id = request.get("id")

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": PROTOCOL_VERSION,
                    "serverInfo": SERVER_INFO,
                    "capabilities": {"tools": {}, "resources": {}},
                },
            }
        if method == "ping":
            return {"jsonrpc": "2.0", "id": request_id, "result": {}}
        if method == "notifications/initialized":
            return None
        if request_id is None:
            # Any other notification — no response allowed in JSON-RPC
            return None
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": self.list_tools()}}
        if method == "tools/call":
            params = request.get("params") or {}
            name = params.get("name")
            arguments = params.get("arguments") or {}
            return {"jsonrpc": "2.0", "id": request_id, "result": self.call_tool(name, arguments)}
        if method == "resources/read":
            try:
                params = request.get("params")
                if not isinstance(params, dict):
                    raise ValueError("Missing resource parameters")
                result = self._read_resource(params.get("uri"))
                return {"jsonrpc": "2.0", "id": request_id, "result": result}
            except (
                ValueError,
                AuthRequiredError,
                AttachmentNotFoundError,
                UnsafeAttachmentUrlError,
                AttachmentTooLargeError,
                AttachmentUnavailableError,
                AulaApiError,
            ) as exc:
                return self._resource_error(request_id, exc)
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    _MAX_REQUEST_BYTES = 10 * 1024 * 1024  # 10 MB per request

    def serve_stdio(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            if len(line.encode("utf-8")) > self._MAX_REQUEST_BYTES:
                error = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Request too large"}}
                sys.stdout.write(json.dumps(error, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue
            try:
                request = json.loads(line)
            except json.JSONDecodeError as exc:
                error = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                sys.stdout.write(json.dumps(error, ensure_ascii=False) + "\n")
                sys.stdout.flush()
                continue
            response = self.handle_request(request)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
                sys.stdout.flush()
