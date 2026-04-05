from __future__ import annotations

import json
import os
import shutil
import time
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import aula_oauth_capture
from aula_mcp.client import AulaClient, AulaContext
from aula_mcp.config import FALLBACK_STATE_DIR, LEGACY_TOKENS_FILE, _resolve_default_state_file
from aula_mcp.normalize import normalize_overview
from aula_mcp.server import McpServer
from aula_mcp.state import AulaState, load_state, save_state


class StateTests(unittest.TestCase):
    def test_default_state_file_falls_back_when_primary_not_writable(self) -> None:
        with patch("aula_mcp.config._directory_is_writable", side_effect=[False, True]):
            self.assertEqual(_resolve_default_state_file(), FALLBACK_STATE_DIR / "session.json")

    def test_state_detects_csrf_refresh_token_as_session(self) -> None:
        state = AulaState(
            refresh_token="same-token",
            cookies=[{"name": "Csrfp-Token", "value": "same-token"}, {"name": "PHPSESSID", "value": "abc"}],
        )
        self.assertFalse(state.usable_refresh_token)
        self.assertEqual(state.detect_auth_method(), "session")

    def test_state_round_trip(self) -> None:
        temp_dir = Path(".test-artifacts")
        temp_dir.mkdir(exist_ok=True)
        path = temp_dir / "session.json"
        try:
            state = AulaState(access_token="token", refresh_token="refresh", expires_at=12345)
            save_state(state, path)
            loaded = load_state(path)
            self.assertEqual(loaded.access_token, "token")
            self.assertEqual(loaded.refresh_token, "refresh")
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

    def test_newer_legacy_tokens_are_imported(self) -> None:
        temp_dir = Path(".test-artifacts")
        temp_dir.mkdir(exist_ok=True)
        state_path = temp_dir / "session.json"
        legacy_payload = {
            "access_token": "legacy-token",
            "refresh_token": "legacy-refresh",
            "expires_at": 9999999999,
            "cookies": [],
        }
        original_exists = LEGACY_TOKENS_FILE.exists()
        original_text = LEGACY_TOKENS_FILE.read_text(encoding="utf-8") if original_exists else None
        try:
            save_state(AulaState(access_token="state-token", refresh_token="state-refresh", expires_at=1), state_path)
            time.sleep(1)
            LEGACY_TOKENS_FILE.write_text(json.dumps(legacy_payload), encoding="utf-8")
            loaded = load_state(state_path)
            self.assertEqual(loaded.access_token, "legacy-token")
            self.assertEqual(loaded.source, "legacy")
        finally:
            if original_exists and original_text is not None:
                LEGACY_TOKENS_FILE.write_text(original_text, encoding="utf-8")
            elif LEGACY_TOKENS_FILE.exists():
                LEGACY_TOKENS_FILE.unlink()
            shutil.rmtree(temp_dir, ignore_errors=True)


class OAuthCaptureTests(unittest.TestCase):
    def test_find_browser_prefers_platform_specific_binary(self) -> None:
        with patch.object(aula_oauth_capture.sys, "platform", "darwin"):
            with patch("aula_oauth_capture.os.path.exists", side_effect=lambda path: path == "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"):
                with patch("aula_oauth_capture.shutil.which", return_value=None):
                    name, path = aula_oauth_capture.find_browser()
        self.assertEqual(name, "Google Chrome")
        self.assertEqual(path, "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")

    def test_find_browser_falls_back_to_path_lookup(self) -> None:
        with patch.object(aula_oauth_capture.sys, "platform", "win32"):
            with patch("aula_oauth_capture.os.path.exists", return_value=False):
                with patch("aula_oauth_capture.shutil.which", side_effect=lambda name: "C:\\Tools\\chrome.exe" if name == "chrome" else None):
                    name, path = aula_oauth_capture.find_browser()
        self.assertEqual(name, "Google Chrome")
        self.assertEqual(path, "C:\\Tools\\chrome.exe")

    def test_get_ws_url_prefers_exact_authorize_url(self) -> None:
        targets = [
            {"type": "page", "url": "https://www.aula.dk/portal/", "webSocketDebuggerUrl": "ws://portal"},
            {"type": "page", "url": "https://login.aula.dk/simplesaml/module.php/oidc/authorize.php?foo=bar", "webSocketDebuggerUrl": "ws://auth"},
        ]
        ws_url = aula_oauth_capture.get_ws_url(
            targets,
            preferred_url="https://login.aula.dk/simplesaml/module.php/oidc/authorize.php?foo=bar",
        )
        self.assertEqual(ws_url, "ws://auth")


class NormalizeTests(unittest.TestCase):
    def test_normalize_overview_handles_multiple_children_and_missing_data(self) -> None:
        snapshot = {
            "generated_at": "2026-03-31T12:00:00Z",
            "days_ahead": 7,
            "available_widgets": ["0004", "0057"],
            "provider_support": {"meebook_weekplan": True, "docendo_weekplan": True, "easyiq_weekplan": False},
            "children": [
                {"child_id": "1", "user_id": "u1", "name": "Alice Example", "institution": "School A", "daily_overview": []},
                {"child_id": "2", "user_id": "u2", "name": "Bob Example", "institution": "School B", "daily_overview": [{"present": True}]},
            ],
            "calendar": [
                {"title": "Math", "belongsToProfiles": ["1"], "startDateTime": "2026-04-01T08:00:00+00:00", "endDateTime": "2026-04-01T09:00:00+00:00", "primaryResource": {"name": "Room 1"}, "type": "lesson"}
            ],
            "threads": {"threads": [{"id": 5, "subject": "Hej", "isUnread": True}]},
            "weekplans": {},
            "easyiq": {},
        }
        normalized = normalize_overview(snapshot)
        self.assertEqual(len(normalized["children"]), 2)
        self.assertEqual(normalized["messages"]["unread_threads"], 1)
        self.assertEqual(len(normalized["children"][0]["calendar_events"]), 1)
        self.assertEqual(normalized["children"][1]["calendar_events"], [])
        self.assertEqual(normalized["available_widgets"], ["0004", "0057"])
        self.assertEqual(normalized["provider_support"]["docendo_weekplan"], True)
        self.assertEqual(normalized["provider_support"]["easyiq_weekplan"], False)


class NormalizeNewSourcesTests(unittest.TestCase):
    def test_normalize_posts(self) -> None:
        snapshot = {
            "posts": [
                {
                    "id": 1,
                    "title": "Newsletter",
                    "content": {"html": "<p>Hello</p>"},
                    "publishedAt": "2026-04-01T10:00:00Z",
                    "author": {"name": "Teacher A"},
                    "attachments": [{"id": 1}, {"id": 2}],
                }
            ]
        }
        result = normalize_overview(snapshot)
        self.assertEqual(len(result["posts"]), 1)
        post = result["posts"][0]
        self.assertEqual(post["id"], 1)
        self.assertEqual(post["title"], "Newsletter")
        self.assertEqual(post["html_content"], "<p>Hello</p>")
        self.assertEqual(post["published_at"], "2026-04-01T10:00:00Z")
        self.assertEqual(post["author"], "Teacher A")
        self.assertEqual(post["attachment_count"], 2)

    def test_normalize_posts_empty(self) -> None:
        result = normalize_overview({})
        self.assertEqual(result["posts"], [])

    def test_normalize_notifications(self) -> None:
        snapshot = {
            "notifications": [
                {
                    "notificationEventType": "NewMessage",
                    "notificationArea": "messaging",
                    "senderName": "Teacher B",
                    "triggered": "2026-04-01T09:00:00Z",
                    "threadId": 42,
                    "mediaId": None,
                    "albumId": None,
                    "institutionCode": "12345",
                }
            ]
        }
        result = normalize_overview(snapshot)
        self.assertEqual(len(result["notifications"]), 1)
        n = result["notifications"][0]
        self.assertEqual(n["event_type"], "NewMessage")
        self.assertEqual(n["area"], "messaging")
        self.assertEqual(n["sender_name"], "Teacher B")
        self.assertEqual(n["thread_id"], 42)
        self.assertEqual(n["institution_code"], "12345")

    def test_normalize_easyiq_links(self) -> None:
        snapshot = {
            "easyiq_links": {
                "panels": [
                    {
                        "name": "Parents School A",
                        "links": [
                            {
                                "name": "Skolens hjemmeside",
                                "url": "https://dybkaerskolen.aula.dk",
                                "iconpath": "https://skoleportal.easyiqcloud.dk/Skolelinks/GetIcon/2840",
                                "scope": 50,
                                "ssoaulatoschoolportal": False,
                            }
                        ],
                    }
                ]
            }
        }
        result = normalize_overview(snapshot)
        self.assertEqual(len(result["easyiq_links"]), 1)
        link = result["easyiq_links"][0]
        self.assertEqual(link["panel_name"], "Parents School A")
        self.assertEqual(link["name"], "Skolens hjemmeside")
        self.assertEqual(link["url"], "https://dybkaerskolen.aula.dk")
        self.assertTrue(result["available_sources"]["easyiq_links"])

    def test_normalize_important_dates(self) -> None:
        snapshot = {
            "important_dates": [
                {
                    "title": "Parent Meeting",
                    "creator": {"name": "Admin"},
                    "invitedGroups": [{"name": "6.A", "institutionName": "School A"}],
                    "timeSlot": {
                        "timeSlots": [{"startDate": "2026-04-10", "endDate": "2026-04-10"}]
                    },
                }
            ]
        }
        result = normalize_overview(snapshot)
        self.assertEqual(len(result["important_dates"]), 1)
        d = result["important_dates"][0]
        self.assertEqual(d["title"], "Parent Meeting")
        self.assertEqual(d["creator_name"], "Admin")
        self.assertEqual(d["start_date"], "2026-04-10")
        self.assertEqual(d["invited_groups"], [{"name": "6.A", "institution_name": "School A"}])

    def test_normalize_birthdays(self) -> None:
        snapshot = {
            "birthdays": [
                {
                    "name": "Alice",
                    "birthday": "2026-04-05",
                    "mainGroupName": "6.A",
                    "relatedChildInstitutionProfileIds": [101, 102],
                }
            ]
        }
        result = normalize_overview(snapshot)
        self.assertEqual(len(result["birthdays"]), 1)
        b = result["birthdays"][0]
        self.assertEqual(b["name"], "Alice")
        self.assertEqual(b["birthday"], "2026-04-05")
        self.assertEqual(b["main_group_name"], "6.A")
        self.assertEqual(b["related_children_ids"], [101, 102])

    def test_normalize_docendo_match(self) -> None:
        snapshot = {
            "children": [
                {
                    "child_id": "1", "user_id": "u1", "name": "Bob Example",
                    "institution": "School A", "main_group_name": "6.A", "daily_overview": [],
                }
            ],
            "docendo": [
                {
                    "name": "6.A",
                    "events": [
                        {
                            "color": "blue", "startTime": "08:00", "endTime": "09:00",
                            "title": "Math", "description": "Algebra",
                            "learningGoal": "Solve equations", "notesForStudents": "Bring calculator",
                        }
                    ],
                }
            ],
        }
        result = normalize_overview(snapshot)
        child = result["children"][0]
        self.assertEqual(len(child["docendo_weekplan"]), 1)
        ev = child["docendo_weekplan"][0]
        self.assertEqual(ev["title"], "Math")
        self.assertEqual(ev["color"], "blue")
        self.assertEqual(ev["learning_goal"], "Solve equations")

    def test_normalize_docendo_no_match(self) -> None:
        snapshot = {
            "children": [
                {
                    "child_id": "1", "user_id": "u1", "name": "Bob Example",
                    "institution": "School A", "main_group_name": "7.B", "daily_overview": [],
                }
            ],
            "docendo": [
                {
                    "name": "6.A",
                    "events": [{"color": "blue", "startTime": "08:00", "endTime": "09:00", "title": "Math", "description": None, "learningGoal": None, "notesForStudents": None}],
                }
            ],
        }
        result = normalize_overview(snapshot)
        self.assertEqual(result["children"][0]["docendo_weekplan"], [])

    def test_normalize_meebook_books_match(self) -> None:
        snapshot = {
            "children": [
                {
                    "child_id": "1", "user_id": "u1", "name": "Alice Example",
                    "institution": "School A", "main_group_name": "6.A", "daily_overview": [],
                }
            ],
            "meebook_books": [
                {"name": "Alice Andersen", "unilogin": "alice1", "books": [{"id": 10, "title": "Harry Potter", "category": "Fiction"}]},
            ],
        }
        result = normalize_overview(snapshot)
        child = result["children"][0]
        self.assertEqual(len(child["meebook_books"]), 1)
        self.assertEqual(child["meebook_books"][0]["title"], "Harry Potter")
        self.assertEqual(child["meebook_books"][0]["id"], 10)

    def test_normalize_meebook_notifications_match(self) -> None:
        snapshot = {
            "children": [
                {
                    "child_id": "1", "user_id": "u1", "name": "Alice Example",
                    "institution": "School A", "main_group_name": "6.A", "daily_overview": [],
                }
            ],
            "meebook_notifications": [
                {
                    "id": 5, "date": "2026-04-01", "type": "assignment",
                    "data": {"studentName": "Alice Andersen", "groupName": "6.A", "categories": ["Math"], "senderName": "Teacher C"},
                }
            ],
        }
        result = normalize_overview(snapshot)
        child = result["children"][0]
        self.assertEqual(len(child["meebook_notifications"]), 1)
        notif = child["meebook_notifications"][0]
        self.assertEqual(notif["id"], 5)
        self.assertEqual(notif["group_name"], "6.A")
        self.assertEqual(notif["sender_name"], "Teacher C")
        self.assertEqual(notif["categories"], ["Math"])


class ServerTests(unittest.TestCase):
    def test_tools_list_contains_overview_tool(self) -> None:
        server = McpServer()
        tools = server.list_tools()
        self.assertTrue(any(tool["name"] == "aula_get_overview" for tool in tools))

    def test_unknown_tool_returns_error(self) -> None:
        server = McpServer()
        result = server.call_tool("missing", {})
        self.assertTrue(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertIn("Unknown tool", payload["error"])


class ClientTests(unittest.TestCase):
    def test_get_threads_primes_session_before_fetch(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")
        context = AulaContext(
            api_base="https://example.invalid",
            profiles=[
                {
                    "institutionProfiles": [{"id": 10}, {"id": 20}],
                    "children": [],
                }
            ],
            profile_context={},
        )
        calls: list[tuple[str, dict[str, object]]] = []

        def fake_api_call(_state: AulaState, method_name: str, **params: object) -> dict[str, object]:
            calls.append((method_name, params))
            return {"data": {}}

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "get_context", return_value=context):
                with patch.object(client, "_api_call", side_effect=fake_api_call):
                    client.get_threads()

        self.assertEqual(
            [name for name, _ in calls],
            ["messaging.getFolders", "messaging.getCommonInboxes", "messaging.getThreads"],
        )

    def test_merge_cookies_persists_response_cookie(self) -> None:
        client = AulaClient()
        state = AulaState()
        with patch.object(client.auth, "save", return_value=state):
            client._merge_cookies(state, ["PHPSESSID=abc123; Path=/; HttpOnly"], "https://www.aula.dk/api/v23/?method=profiles.getProfilesByLogin")
        self.assertTrue(any(cookie.get("name") == "PHPSESSID" and cookie.get("value") == "abc123" for cookie in state.cookies))

    def test_append_access_token_adds_query_param(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="abc.def", refresh_token="refresh")
        url = client._append_access_token("https://www.aula.dk/api/v23/?method=profiles.getProfilesByLogin", state)
        self.assertIn("access_token=abc.def", url)

    def test_handle_auth_failure_preserves_refresh_path(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh", expires_at=123)
        with patch.object(client.auth, "save", return_value=state):
            with self.assertRaisesRegex(Exception, "refresh required"):
                client._handle_auth_failure(state, 401)
        self.assertEqual(state.access_token, "")
        self.assertFalse(state.reauth_required)

    def test_request_json_primes_session_after_refresh(self) -> None:
        client = AulaClient()
        original_state = AulaState(access_token="stale-token", refresh_token="refresh-token", expires_at=123)
        refreshed_state = AulaState(access_token="fresh-token", refresh_token="refresh-token-2", expires_at=456)

        http_error = urllib.error.HTTPError(
            "https://www.aula.dk/api/v23/?method=posts.getAllPosts",
            403,
            "Forbidden",
            hdrs=None,
            fp=None,
        )

        call_count = {"count": 0}

        class FakeHeaders:
            def get_all(self, _name: str) -> list[str]:
                return []

        class FakeResponse:
            headers = FakeHeaders()

            def read(self) -> bytes:
                return b'{"data":{"posts":[]}}'

            def __enter__(self) -> "FakeResponse":
                return self

            def __exit__(self, exc_type, exc, tb) -> None:
                return None

        def fake_urlopen(_request, timeout=30):
            call_count["count"] += 1
            if call_count["count"] == 1:
                raise http_error
            return FakeResponse()

        with patch.object(client, "_invalidate_access_token", return_value=original_state):
            with patch.object(client.auth, "refresh_access_token", return_value=refreshed_state):
                with patch.object(client, "_prime_refreshed_session") as prime_session:
                    with patch("urllib.request.urlopen", side_effect=fake_urlopen):
                        result = client._request_json(
                            "GET",
                            "https://www.aula.dk/api/v23/?method=posts.getAllPosts&access_token=stale-token",
                            state=original_state,
                        )

        self.assertEqual(result, {"data": {"posts": []}})
        prime_session.assert_called_once_with(refreshed_state)

    def test_decode_jwt_payload_extracts_subject(self) -> None:
        client = AulaClient()
        encoded = __import__("base64").urlsafe_b64encode(
            json.dumps({"sub": "guardian123", "aud": "0029"}).encode("utf-8")
        ).decode("ascii").rstrip("=")
        decoded = client._decode_jwt_payload(f"header.{encoded}.sig")
        self.assertEqual(decoded["sub"], "guardian123")

    def test_guardian_user_id_falls_back_to_widget_token_subject(self) -> None:
        client = AulaClient()
        context = AulaContext(api_base="https://example.invalid", profiles=[{"children": []}], profile_context={})
        encoded = __import__("base64").urlsafe_b64encode(
            json.dumps({"sub": "guardian123"}).encode("utf-8")
        ).decode("ascii").rstrip("=")
        with patch.object(client, "get_widget_token", return_value=f"header.{encoded}.sig"):
            self.assertEqual(client._guardian_user_id(context), "guardian123")

    def test_docendo_weekplan_sends_browser_style_headers(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")
        captured: dict[str, object] = {}

        def fake_request_json(method: str, url: str, *, state: AulaState, payload=None, extra_headers=None, retry_on_auth_failure=True):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = extra_headers
            return {"data": {"weekPlans": []}}

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "get_widget_token", return_value="Bearer widget-token"):
                with patch.object(client, "_request_json", side_effect=fake_request_json):
                    client.get_docendo_weekplan()

        self.assertEqual(captured["method"], "GET")
        self.assertIn("group=undefined", str(captured["url"]))
        self.assertEqual(
            captured["headers"],
            {
                "Authorization": "Bearer widget-token",
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def test_meebook_books_uses_har_verified_widget_id(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")
        context = AulaContext(
            api_base="https://example.invalid",
            profiles=[
                {
                    "institutionProfiles": [{"institutionCode": "100001"}],
                    "children": [{"userId": "child001"}],
                }
            ],
            profile_context={},
        )

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "get_context", return_value=context):
                with patch.object(client, "_guardian_user_id", return_value="guardian123"):
                    with patch.object(client, "get_widget_token", return_value="Bearer token") as get_widget_token:
                        with patch.object(client, "_request_json", return_value=[]):
                            client.get_meebook_reading_books()

        get_widget_token.assert_called_once_with("0003")

    def test_meebook_notifications_uses_har_verified_widget_id(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")
        context = AulaContext(
            api_base="https://example.invalid",
            profiles=[
                {
                    "institutionProfiles": [{"institutionCode": "100001"}],
                    "children": [{"userId": "child001"}],
                }
            ],
            profile_context={},
        )

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "get_context", return_value=context):
                with patch.object(client, "_guardian_user_id", return_value="guardian123"):
                    with patch.object(client, "get_widget_token", return_value="Bearer token") as get_widget_token:
                        with patch.object(client, "_request_json", return_value={"notifications": {"items": []}}):
                            client.get_meebook_notifications()

        get_widget_token.assert_called_once_with("0119")

    def test_easyiq_weekplan_includes_har_verified_headers(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh", cookies=[{"name": "Csrfp-Token", "value": "csrf-token"}])
        captured: dict[str, object] = {}

        def fake_request_json(method: str, url: str, *, state: AulaState, payload=None, extra_headers=None, retry_on_auth_failure=True):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = payload
            captured["headers"] = extra_headers
            return {}

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "_configured_widget_ids", return_value={"0001"}):
                with patch.object(client, "get_widget_token", return_value="Bearer widget-token"):
                    with patch.object(client, "_request_json", side_effect=fake_request_json):
                        client.get_easyiq_weekplan("guardian123", "child001", ["100001", "100002"], "2026-W14")

        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["payload"], {
            "sessionId": "guardian123",
            "currentWeekNr": "2026-W14",
            "userProfile": "guardian",
            "institutionFilter": ["100001", "100002"],
            "childFilter": ["child001"],
        })
        self.assertEqual(
            captured["headers"],
            {
                "Authorization": "Bearer widget-token",
                "x-aula-userprofile": "guardian",
                "x-aula-institutionfilter": "100001,100002",
                "Csrfp-Token": "csrf-token",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def test_provider_calls_are_skipped_when_widget_not_configured(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "_configured_widget_ids", return_value=set()):
                with patch.object(client, "get_widget_token") as get_widget_token:
                    self.assertEqual(client.get_minuddannelse_weekplans("guardian", ["child"], ["100001"], "2026-W14"), {})
                    self.assertEqual(client.get_mu_opgaver("guardian", ["child"], "2026-W14"), {})
                    self.assertEqual(client.get_huskelisten("guardian", ["child"], ["100001"], 7), [])
                    self.assertEqual(client.get_easyiq_weekplan("guardian", "child", ["100001"], "2026-W14"), {})
                    self.assertEqual(client.get_easyiq_links("guardian", ["child"], ["100001"], "2026-W14"), {})

        get_widget_token.assert_not_called()

    def test_easyiq_links_uses_account_widget_contract(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh", cookies=[{"name": "Csrfp-Token", "value": "csrf-token"}])
        captured: dict[str, object] = {}

        def fake_request_json(method: str, url: str, *, state: AulaState, payload=None, extra_headers=None, retry_on_auth_failure=True):
            captured["method"] = method
            captured["url"] = url
            captured["payload"] = payload
            captured["headers"] = extra_headers
            return {}

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "_configured_widget_ids", return_value={"0018"}):
                with patch.object(client, "get_widget_token", return_value="Bearer widget-token"):
                    with patch.object(client, "_request_json", side_effect=fake_request_json):
                        client.get_easyiq_links("guardian123", ["child001", "child002"], ["100001", "100002"], "2026-W14")

        self.assertEqual(captured["method"], "POST")
        self.assertEqual(captured["url"], "https://api.easyiqcloud.dk/api/aula/links")
        self.assertEqual(captured["payload"], {
            "sessionId": "guardian123",
            "currentWeekNr": "2026-W14",
            "userProfile": "guardian",
            "institutionFilter": ["100001", "100002"],
            "childFilter": ["child001", "child002"],
        })
        self.assertEqual(
            captured["headers"],
            {
                "Authorization": "bearer widget-token",
                "x-aula-userprofile": "guardian",
                "x-aula-institutionfilter": "100001,100002",
                "Csrfp-Token": "csrf-token",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def test_huskelisten_uses_local_timezone_header(self) -> None:
        client = AulaClient()
        state = AulaState(access_token="token", refresh_token="refresh")
        captured: dict[str, object] = {}

        def fake_request_json(method: str, url: str, *, state: AulaState, payload=None, extra_headers=None, retry_on_auth_failure=True):
            captured["headers"] = extra_headers
            return []

        with patch.object(client, "_authorized_state", return_value=state):
            with patch.object(client, "_configured_widget_ids", return_value={"0062"}):
                with patch.object(client, "get_widget_token", return_value="widget-token"):
                    with patch.object(client, "_local_timezone_name", return_value="America/Los_Angeles"):
                        with patch.object(client, "_request_json", side_effect=fake_request_json):
                            client.get_huskelisten("guardian", ["child"], ["100001"], 7)

        self.assertEqual(captured["headers"]["zone"], "America/Los_Angeles")


if __name__ == "__main__":
    unittest.main()
