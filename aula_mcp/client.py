from __future__ import annotations

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from http.cookies import SimpleCookie
from base64 import urlsafe_b64decode
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfoNotFoundError
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlparse, urlunparse

from .auth import AuthManager, AuthRequiredError
from .attachments import AttachmentResource
from .config import (
    AULA_API_BASE,
    DEFAULT_API_VERSION,
    DEFAULT_USER_AGENT,
    DOCENDO_API,
    EASYIQ_API,
    MAX_API_VERSION_ATTEMPTS,
    MEEBOOK_API,
    MIN_UDDANNELSE_API,
    SYSTEMATIC_API,
)
from .state import AulaState


class AulaApiError(RuntimeError):
    pass


class AttachmentNotFoundError(AulaApiError):
    pass


class AttachmentUnavailableError(AulaApiError):
    pass


class UnsafeAttachmentUrlError(AulaApiError):
    pass


class AttachmentTooLargeError(AulaApiError):
    pass


@dataclass(frozen=True)
class ResolvedAttachment:
    id: str
    file_name: str | None
    url: str


@dataclass(frozen=True)
class DownloadedAttachment:
    content: bytes
    mime_type: str


@dataclass
class AulaContext:
    api_base: str
    profiles: list[dict[str, Any]]
    profile_context: dict[str, Any]


class AulaClient:
    MAX_ATTACHMENT_BYTES = 25 * 1024 * 1024
    ATTACHMENT_CHUNK_BYTES = 64 * 1024
    MAX_ATTACHMENT_PARENT_PAGES = 10
    ATTACHMENT_HOSTS = frozenset({"media-prod.aula.dk"})

    def __init__(self, auth_manager: AuthManager | None = None):
        self.auth = auth_manager or AuthManager()
        self._cached_context: AulaContext | None = None

    def _authorized_state(self) -> AulaState:
        status = self.auth.ensure_ready()
        if not status.ok:
            self._cached_context = None
            raise AuthRequiredError(status.message)
        return status.state

    def _cookie_header(self, state: AulaState, host: str) -> str:
        pairs: list[str] = []
        for cookie in state.cookies:
            domain = str(cookie.get("domain", ""))
            if domain.startswith("."):
                matches = host.endswith(domain[1:])
            else:
                matches = host == domain or host.endswith("." + domain)
            if not matches:
                continue
            name = cookie.get("name")
            value = cookie.get("value")
            if name and value is not None:
                pairs.append(f"{name}={value}")
        return "; ".join(pairs)

    def _build_headers(self, state: AulaState, url: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        parsed = urlparse(url)
        headers = {
            "Accept": "application/json",
            "User-Agent": DEFAULT_USER_AGENT,
        }
        cookie = self._cookie_header(state, parsed.hostname or "")
        if cookie:
            headers["Cookie"] = cookie
        if state.csrf_cookie_value:
            headers["csrfp-token"] = state.csrf_cookie_value
        # Mimic browser context — some AULA endpoints enforce CSRF via Origin/Referer.
        if "aula.dk" in (parsed.hostname or ""):
            headers["Origin"] = "https://www.aula.dk"
            headers["Referer"] = "https://www.aula.dk/portal/"
        if extra:
            headers.update(extra)
        return headers

    def _merge_cookies(self, state: AulaState, set_cookie_headers: list[str], url: str) -> None:
        if not set_cookie_headers:
            return
        # OAuth access tokens are not sufficient on their own for all Aula APIs.
        # The first successful Aula API calls also mint/update portal cookies such
        # as PHPSESSID and Csrfp-Token. Persisting those Set-Cookie responses is
        # required to keep messaging/posts working across later requests.
        parsed = urlparse(url)
        request_host = parsed.hostname or ""
        request_path = parsed.path or "/"
        merged = {
            (
                str(cookie.get("name", "")),
                str(cookie.get("domain", "")),
                str(cookie.get("path", "/")),
            ): dict(cookie)
            for cookie in state.cookies
        }
        changed = False
        for header in set_cookie_headers:
            jar = SimpleCookie()
            try:
                jar.load(header)
            except Exception:
                continue
            for morsel in jar.values():
                domain = morsel["domain"] or request_host
                path = morsel["path"] or request_path or "/"
                key = (morsel.key, domain, path)
                merged[key] = {
                    "name": morsel.key,
                    "value": morsel.value,
                    "domain": domain,
                    "path": path,
                    "expires": morsel["expires"] or -1,
                    "secure": bool(morsel["secure"]),
                    "httpOnly": "httponly" in header.lower(),
                    "sameSite": morsel["samesite"] or "",
                    "session": not bool(morsel["expires"]),
                }
                changed = True
        if changed:
            state.cookies = list(merged.values())
            self.auth.save(state)

    def _append_access_token(self, url: str, state: AulaState) -> str:
        if not state.access_token_present:
            return url
        query_sep = "&" if "?" in url else "?"
        return f"{url}{query_sep}access_token={quote(state.access_token, safe='')}"

    def _strip_access_token(self, url: str) -> str:
        parsed = urlparse(url)
        query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key != "access_token"]
        return urlunparse(parsed._replace(query=urlencode(query, doseq=True)))

    def _invalidate_access_token(self, state: AulaState) -> AulaState:
        state.access_token = ""
        state.expires_at = 0
        state.expires_in = 0
        state.reauth_required = False
        state.last_error = ""
        return self.auth.save(state)

    def _handle_auth_failure(self, state: AulaState, status_code: int) -> None:
        self._cached_context = None
        if state.usable_refresh_token:
            self._invalidate_access_token(state)
            raise AuthRequiredError(f"AULA rejected the current access token with HTTP {status_code}; refresh required.")
        state.reauth_required = True
        state.last_error = f"AULA rejected the current session with HTTP {status_code}."
        self.auth.save(state)
        raise AuthRequiredError(state.last_error)

    def _prime_refreshed_session(self, state: AulaState) -> None:
        # A freshly refreshed OAuth token is not always enough for all Aula APIs.
        # Rebuilding profile context immediately after refresh helps mint the
        # portal cookies that endpoints like posts/messages expect.
        self._cached_context = None
        try:
            api_base, profiles = self._find_api_base_with_profiles(state)
            profile_context_response = self._request_json(
                "GET",
                self._append_access_token(f"{api_base}?method=profiles.getProfileContext&portalrole=guardian", state),
                state=state,
                retry_on_auth_failure=False,
            )
            self._cached_context = AulaContext(
                api_base=api_base,
                profiles=profiles,
                profile_context=(profile_context_response.get("data") or {}),
            )
        except Exception:
            self._cached_context = None

    def _request_json(
        self,
        method: str,
        url: str,
        *,
        state: AulaState,
        payload: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        retry_on_auth_failure: bool = True,
    ) -> dict[str, Any]:
        data = None
        headers = self._build_headers(state, url, extra_headers)
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                self._merge_cookies(state, response.headers.get_all("Set-Cookie") or [], url)
                content = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            if exc.code in {401, 403}:
                if retry_on_auth_failure and state.usable_refresh_token:
                    exc.close()
                    self._invalidate_access_token(state)
                    refreshed = self.auth.refresh_access_token(state)
                    self._prime_refreshed_session(refreshed)
                    refreshed_url = self._append_access_token(self._strip_access_token(url), refreshed)
                    return self._request_json(
                        method,
                        refreshed_url,
                        state=refreshed,
                        payload=payload,
                        extra_headers=extra_headers,
                        retry_on_auth_failure=False,
                    )
                exc.close()
                self._handle_auth_failure(state, exc.code)
            exc.close()
            raise AulaApiError(f"AULA API request failed with HTTP {exc.code}.") from exc
        except urllib.error.URLError:
            raise AulaApiError("AULA API network request failed.") from None
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise AulaApiError("AULA API returned an invalid JSON response.") from exc

    def _find_api_base_with_profiles(self, state: AulaState) -> tuple[str, list]:
        """Return (api_base_url, profiles_list) — profiles come free from the version probe."""
        for version in range(DEFAULT_API_VERSION, DEFAULT_API_VERSION + MAX_API_VERSION_ATTEMPTS):
            base = f"{AULA_API_BASE}{version}"
            url = self._append_access_token(f"{base}?method=profiles.getProfilesByLogin", state)
            try:
                response = self._request_json("GET", url, state=state)
            except AulaApiError as exc:
                if "HTTP 410" in str(exc):
                    continue
                raise
            profiles = (response.get("data") or {}).get("profiles") or []
            if profiles:
                return base, profiles
        raise AulaApiError("Could not discover a working AULA API version.")

    def _find_api_base(self, state: AulaState) -> str:
        base, _ = self._find_api_base_with_profiles(state)
        return base

    def _api_call(self, state: AulaState, method_name: str, **params: Any) -> dict[str, Any]:
        base = self._cached_context.api_base if self._cached_context else self._find_api_base(state)
        query = {"method": method_name}
        query.update(params)
        url = self._append_access_token(f"{base}?{urlencode(query, doseq=True)}", state)
        return self._request_json("GET", url, state=state)

    def get_context(self) -> AulaContext:
        if self._cached_context is not None:
            return self._cached_context
        state = self._authorized_state()
        # _find_api_base already calls profiles.getProfilesByLogin to confirm the version.
        # Re-use that response directly to avoid a duplicate HTTP round-trip.
        api_base, profiles = self._find_api_base_with_profiles(state)
        profile_context_response = self._request_json(
            "GET",
            self._append_access_token(f"{api_base}?method=profiles.getProfileContext&portalrole=guardian", state),
            state=state,
        )
        profile_context = (profile_context_response.get("data") or {})
        context = AulaContext(api_base=api_base, profiles=profiles, profile_context=profile_context)
        self._cached_context = context
        return context

    def _configured_widget_ids(self, context: AulaContext | None = None) -> set[str]:
        current = context or self.get_context()
        page_configuration = current.profile_context.get("pageConfiguration") or {}
        widget_configurations = page_configuration.get("widgetConfigurations") or []
        widget_ids: set[str] = set()
        for config in widget_configurations:
            widget = config.get("widget") or {}
            widget_id = str(widget.get("widgetId", "") or "")
            if widget_id:
                widget_ids.add(widget_id)
        return widget_ids

    def _provider_support(self, context: AulaContext | None = None) -> dict[str, bool]:
        widget_ids = self._configured_widget_ids(context)
        return {
            "minuddannelse_weekplans": "0029" in widget_ids,
            "minuddannelse_tasks": "0030" in widget_ids,
            "huskelisten": "0062" in widget_ids,
            "meebook_weekplan": "0004" in widget_ids,
            "meebook_books": "0003" in widget_ids,
            "meebook_notifications": "0119" in widget_ids,
            "easyiq_weekplan": "0001" in widget_ids,
            "easyiq_links": "0018" in widget_ids,
            "docendo_weekplan": "0057" in widget_ids,
        }

    def _local_timezone_name(self) -> str:
        try:
            tz_name = datetime.now().astimezone().tzinfo
            if tz_name is not None:
                key = getattr(tz_name, "key", None)
                if key:
                    return str(key)
                name = tz_name.tzname(datetime.now())
                if name:
                    return str(name)
        except ZoneInfoNotFoundError:
            pass
        except Exception:
            pass
        return "UTC"

    def get_daily_overview(self, child_id: str | int) -> dict[str, Any]:
        state = self._authorized_state()
        return self._api_call(state, "presence.getDailyOverview", **{"childIds[]": child_id})

    def get_threads(self, page: int = 0, page_size: int = 25) -> dict[str, Any]:
        state = self._authorized_state()
        context = self.get_context()
        institution_profile_ids: list[str] = []
        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                inst_id = str(inst.get("id", ""))
                if inst_id and inst_id not in institution_profile_ids:
                    institution_profile_ids.append(inst_id)
        # Match the browser bootstrap sequence. messaging.getThreads can return
        # 403 unless the session has first been primed with folders and common
        # inboxes for the active institution profiles.
        self._api_call(state, "messaging.getFolders", includeDeletedFolders="false")
        if institution_profile_ids:
            self._api_call(state, "messaging.getCommonInboxes", **{"institutionProfileIds[]": institution_profile_ids})
        # Use the same params as the real browser — sortOn/orderDirection are required.
        # inbox=true and pageSize cause slow/hanging responses at v23.
        return self._api_call(state, "messaging.getThreads", sortOn="date", orderDirection="desc", page=page)

    def get_thread_messages(self, thread_id: str | int, page: int = 0, page_size: int = 50) -> dict[str, Any]:
        state = self._authorized_state()
        return self._api_call(state, "messaging.getMessagesForThread", threadId=thread_id, page=page, pageSize=page_size)

    def get_calendar_events(self, profile_ids: list[str | int], start: datetime, end: datetime) -> dict[str, Any]:
        state = self._authorized_state()
        context = self.get_context()
        payload = {
            "instProfileIds": [str(value) for value in profile_ids],
            "resourceIds": [],
            "start": start.astimezone(timezone.utc).isoformat(),
            "end": end.astimezone(timezone.utc).isoformat(),
        }
        url = self._append_access_token(f"{context.api_base}?method=calendar.getEventsByProfileIdsAndResourceIds", state)
        return self._request_json("POST", url, state=state, payload=payload)

    def get_widget_token(self, widget_id: str, bearer: bool = True) -> str | None:
        state = self._authorized_state()
        response = self._api_call(state, "aulaToken.getAulaToken", widgetId=widget_id)
        token = response.get("data")
        if not token:
            return None
        return f"Bearer {token}" if bearer else str(token)

    def _decode_jwt_payload(self, token: str) -> dict[str, Any]:
        raw_token = token.removeprefix("Bearer ").strip()
        parts = raw_token.split(".")
        if len(parts) < 2:
            return {}
        payload = parts[1]
        padding = "=" * (-len(payload) % 4)
        try:
            decoded = urlsafe_b64decode(payload + padding).decode("utf-8")
            data = json.loads(decoded)
        except Exception:
            return {}
        return data if isinstance(data, dict) else {}

    def _guardian_user_id(self, context: AulaContext) -> str:
        for profile in context.profiles:
            for value in (
                profile.get("userId"),
                profile.get("userProfileId"),
                profile.get("login"),
                profile.get("username"),
            ):
                if value:
                    return str(value)

        for value in (
            context.profile_context.get("userId"),
            context.profile_context.get("sessionId"),
            context.profile_context.get("sessionUUID"),
            context.profile_context.get("login"),
            context.profile_context.get("username"),
        ):
            if value:
                return str(value)

        configured_widget_ids = sorted(self._configured_widget_ids(context))
        fallback_widget_ids = ["0029", "0030", "0062", "0004", "0003", "0119", "0001", "0018", "0057"]
        for widget_id in (configured_widget_ids or fallback_widget_ids):
            try:
                token = self.get_widget_token(widget_id, bearer=False)
            except Exception:
                continue
            if not token:
                continue
            subject = self._decode_jwt_payload(token).get("sub")
            if subject:
                return str(subject)

        return ""

    def get_minuddannelse_weekplans(self, guardian_user_id: str, child_user_ids: list[str], institution_codes: list[str], week: str) -> dict[str, Any]:
        state = self._authorized_state()
        if "0029" not in self._configured_widget_ids():
            return {}
        token = self.get_widget_token("0029")
        if not token:
            return {}
        child_filter = "&childFilter[]=".join(quote(uid) for uid in child_user_ids)
        url = (
            f"{MIN_UDDANNELSE_API}/ugebrev?assuranceLevel=2"
            f"&childFilter[]={child_filter}"
            f"&currentWeekNumber={urllib.parse.quote(week)}"
            f"&isMobileApp=false&placement=narrow"
            f"&sessionUUID={urllib.parse.quote(guardian_user_id)}"
            f"&userProfile=guardian"
        )
        return self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={"Authorization": token, "accept": "application/json"},
        )

    def get_mu_opgaver(self, guardian_user_id: str, child_user_ids: list[str], week: str) -> dict[str, Any]:
        state = self._authorized_state()
        if "0030" not in self._configured_widget_ids():
            return {}
        token = self.get_widget_token("0030")
        if not token:
            return {}
        child_filter = "&childFilter[]=".join(quote(uid) for uid in child_user_ids)
        url = (
            f"{MIN_UDDANNELSE_API}/opgaveliste?assuranceLevel=2"
            f"&childFilter[]={child_filter}"
            f"&currentWeekNumber={urllib.parse.quote(week)}"
            f"&isMobileApp=false&placement=narrow"
            f"&sessionUUID={urllib.parse.quote(guardian_user_id)}"
            f"&userProfile=guardian"
        )
        return self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={"Authorization": token, "accept": "application/json"},
        )

    def get_huskelisten(self, guardian_user_id: str, child_user_ids: list[str], institution_codes: list[str], days_ahead: int = 14) -> Any:
        state = self._authorized_state()
        if "0062" not in self._configured_widget_ids():
            return []
        token = self.get_widget_token("0062", bearer=False)
        if not token:
            return []
        now = datetime.now(timezone.utc)
        from_date = now.strftime("%Y-%m-%d")
        due_date = (now + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
        children = "&children=".join(quote(uid) for uid in child_user_ids)
        institutions = "&institutions=".join(quote(code) for code in institution_codes)
        url = (
            f"{SYSTEMATIC_API}/reminders/v1?children={children}"
            f"&from={from_date}&dueNoLaterThan={due_date}"
            f"&widgetVersion=1.10&userProfile=guardian"
            f"&sessionId={urllib.parse.quote(guardian_user_id)}"
            f"&institutions={institutions}"
        )
        return self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={
                "Accept": "application/json",
                "Aula-Authorization": token,
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
                "zone": self._local_timezone_name(),
            },
        )

    def get_meebook_weekplan(self, guardian_user_id: str, child_user_ids: list[str], institution_codes: list[str], week: str) -> Any:
        state = self._authorized_state()
        token = self.get_widget_token("0004")
        if not token:
            return []
        child_filter = "&childFilter[]=".join(quote(uid) for uid in child_user_ids)
        institution_filter = "&institutionFilter[]=".join(quote(code) for code in institution_codes)
        url = (
            f"{MEEBOOK_API}/relatedweekplan/all?currentWeekNumber={urllib.parse.quote(week)}"
            f"&userProfile=guardian"
            f"&childFilter[]={child_filter}"
            f"&institutionFilter[]={institution_filter}"
        )
        return self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={
                "Accept": "application/json",
                "Authorization": token,
                "sessionuuid": guardian_user_id,
                "x-version": "1.0",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def get_easyiq_weekplan(self, guardian_user_id: str, child_user_id: str, institution_codes: list[str], week: str) -> dict[str, Any]:
        state = self._authorized_state()
        if "0001" not in self._configured_widget_ids():
            return {}
        token = self.get_widget_token("0001")
        if not token:
            return {}
        payload = {
            "sessionId": guardian_user_id,
            "currentWeekNr": week,
            "userProfile": "guardian",
            "institutionFilter": institution_codes,
            "childFilter": [child_user_id],
        }
        return self._request_json(
            "POST",
            f"{EASYIQ_API}/weekplaninfo",
            state=state,
            payload=payload,
            extra_headers={
                "Authorization": token,
                "x-aula-userprofile": "guardian",
                "x-aula-institutionfilter": ",".join(institution_codes),
                "Csrfp-Token": state.csrf_cookie_value,
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def get_easyiq_links(self, guardian_user_id: str, child_user_ids: list[str], institution_codes: list[str], week: str) -> dict[str, Any]:
        state = self._authorized_state()
        if "0018" not in self._configured_widget_ids():
            return {}
        token = self.get_widget_token("0018")
        if not token:
            return {}
        payload = {
            "sessionId": guardian_user_id,
            "currentWeekNr": week,
            "userProfile": "guardian",
            "institutionFilter": institution_codes,
            "childFilter": child_user_ids,
        }
        return self._request_json(
            "POST",
            f"{EASYIQ_API}/links",
            state=state,
            payload=payload,
            extra_headers={
                "Authorization": f"bearer {token.removeprefix('Bearer ')}" if token.startswith("Bearer ") else token,
                "x-aula-userprofile": "guardian",
                "x-aula-institutionfilter": ",".join(institution_codes),
                "Csrfp-Token": state.csrf_cookie_value,
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )

    def get_posts(self, limit: int = 10, index: int = 0) -> list[Any]:
        state = self._authorized_state()
        context = self.get_context()
        institution_profile_ids: list[str] = []
        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                inst_id = str(inst.get("id", ""))
                if inst_id and inst_id not in institution_profile_ids:
                    institution_profile_ids.append(inst_id)
            for child in profile.get("children", []) or []:
                child_id = str(child.get("id", ""))
                if child_id and child_id not in institution_profile_ids:
                    institution_profile_ids.append(child_id)
        response = self._api_call(
            state,
            "posts.getAllPosts",
            parent="profile",
            index=index,
            limit=limit,
            **{"institutionProfileIds[]": institution_profile_ids},
        )
        return (response.get("data") or {}).get("posts") or []

    def resolve_attachment(self, resource: AttachmentResource) -> ResolvedAttachment:
        if resource.parent_type == "post" and resource.post_id is not None:
            return self._resolve_post_attachment(resource.post_id, resource.attachment_id)
        if (
            resource.parent_type == "message"
            and resource.thread_id is not None
            and resource.message_id is not None
        ):
            return self._resolve_message_attachment(
                resource.thread_id,
                resource.message_id,
                resource.attachment_id,
            )
        raise AttachmentNotFoundError("Attachment resource not found.")

    def _resolve_post_attachment(self, post_id: str, attachment_id: str) -> ResolvedAttachment:
        page_size = 100
        for page in range(self.MAX_ATTACHMENT_PARENT_PAGES):
            posts = self.get_posts(limit=page_size, index=page * page_size)
            for post in posts:
                if isinstance(post, dict) and str(post.get("id")) == post_id:
                    return self._attachment_from_parent(post, attachment_id)
            if len(posts) < page_size:
                break
        raise AttachmentNotFoundError("Attachment parent not found.")

    def _resolve_message_attachment(
        self,
        thread_id: str,
        message_id: str,
        attachment_id: str,
    ) -> ResolvedAttachment:
        page_size = 100
        for page in range(self.MAX_ATTACHMENT_PARENT_PAGES):
            response = self.get_thread_messages(thread_id, page=page, page_size=page_size)
            data = response.get("data") or {}
            if isinstance(data, list):
                messages = data
            else:
                messages = data.get("messages") or data.get("items") or []
            for message in messages:
                if isinstance(message, dict) and str(message.get("id")) == message_id:
                    return self._attachment_from_parent(message, attachment_id)
            if len(messages) < page_size:
                break
        raise AttachmentNotFoundError("Attachment parent not found.")

    def _attachment_from_parent(
        self,
        parent: dict[str, Any],
        attachment_id: str,
    ) -> ResolvedAttachment:
        attachments = parent.get("attachments")
        if not isinstance(attachments, list):
            attachments = []
        for attachment in attachments:
            if not isinstance(attachment, dict) or str(attachment.get("id")) != attachment_id:
                continue
            file_metadata = attachment.get("file")
            if not isinstance(file_metadata, dict):
                file_metadata = {}
            url = file_metadata.get("url")
            if not isinstance(url, str) or not url:
                raise AttachmentUnavailableError("Attachment download is unavailable.")
            file_name = attachment.get("name") or file_metadata.get("name")
            return ResolvedAttachment(
                id=attachment_id,
                file_name=str(file_name) if file_name not in {None, ""} else None,
                url=url,
            )
        raise AttachmentNotFoundError("Attachment not found on parent.")

    def download_attachment(self, resource: AttachmentResource) -> DownloadedAttachment:
        resolved = self.resolve_attachment(resource)
        state = self._authorized_state()
        return self._request_attachment_bytes(resolved.url, state)

    def _validate_attachment_url(self, url: str) -> None:
        try:
            parsed = urlparse(url)
            port = parsed.port
        except ValueError as exc:
            raise UnsafeAttachmentUrlError("Attachment download target is not trusted.") from exc
        if (
            parsed.scheme != "https"
            or parsed.username is not None
            or parsed.password is not None
            or parsed.hostname not in self.ATTACHMENT_HOSTS
            or port not in {None, 443}
        ):
            raise UnsafeAttachmentUrlError("Attachment download target is not trusted.")

    def _request_attachment_bytes(
        self,
        url: str,
        state: AulaState,
    ) -> DownloadedAttachment:
        self._validate_attachment_url(url)
        client = self

        class ValidatingRedirectHandler(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                client._validate_attachment_url(newurl)
                return super().redirect_request(req, fp, code, msg, headers, newurl)

        headers = self._build_headers(state, url, {"Accept": "*/*"})
        request = urllib.request.Request(url, headers=headers, method="GET")
        response = None
        try:
            opener = urllib.request.build_opener(ValidatingRedirectHandler())
            response = opener.open(request, timeout=30)
            declared_length = response.headers.get("Content-Length")
            if declared_length:
                try:
                    length = int(declared_length)
                except ValueError:
                    length = -1
                if length > self.MAX_ATTACHMENT_BYTES:
                    raise AttachmentTooLargeError("Attachment exceeds the 25 MiB limit.")

            body = bytearray()
            while True:
                chunk = response.read(self.ATTACHMENT_CHUNK_BYTES)
                if not chunk:
                    break
                body.extend(chunk)
                if len(body) > self.MAX_ATTACHMENT_BYTES:
                    raise AttachmentTooLargeError("Attachment exceeds the 25 MiB limit.")

            raw_content_type = response.headers.get("Content-Type") or ""
            mime_type = raw_content_type.partition(";")[0].strip().lower()
            if not mime_type or "/" not in mime_type:
                mime_type = "application/octet-stream"
            return DownloadedAttachment(bytes(body), mime_type)
        except (AttachmentTooLargeError, UnsafeAttachmentUrlError):
            raise
        except urllib.error.HTTPError as exc:
            exc.close()
            raise AttachmentUnavailableError(
                f"Attachment download failed with HTTP {exc.code}."
            ) from exc
        except (urllib.error.URLError, TimeoutError):
            raise AttachmentUnavailableError("Attachment download failed.") from None
        except Exception:
            raise AttachmentUnavailableError("Attachment download failed.") from None
        finally:
            if response is not None:
                response.close()

    def get_notifications(self) -> list[Any]:
        state = self._authorized_state()
        context = self.get_context()
        child_ids: list[str] = []
        institution_codes: list[str] = []
        for profile in context.profiles:
            for child in profile.get("children", []) or []:
                cid = str(child.get("id", ""))
                if cid and cid not in child_ids:
                    child_ids.append(cid)
            for inst in profile.get("institutionProfiles", []) or []:
                code = str(inst.get("institutionCode", ""))
                if code and code not in institution_codes:
                    institution_codes.append(code)
        response = self._api_call(
            state,
            "notifications.getNotificationsForActiveProfile",
            **{"activeChildrenIds[]": child_ids, "activeInstitutionCodes[]": institution_codes},
        )
        data = response.get("data") or {}
        if isinstance(data, list):
            return data
        return data.get("notifications") or []

    def get_important_dates(self) -> list[Any]:
        state = self._authorized_state()
        response = self._api_call(state, "calendar.getImportantDates", limit=11, **{"include_today": "false"})
        data = response.get("data") or {}
        if isinstance(data, list):
            return data
        return data.get("importantDates") or data.get("events") or []

    def get_birthday_events(self) -> list[Any]:
        state = self._authorized_state()
        context = self.get_context()
        inst_codes: list[str] = []
        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                code = str(inst.get("institutionCode", ""))
                if code and code not in inst_codes:
                    inst_codes.append(code)
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=14)
        response = self._api_call(
            state,
            "calendar.getBirthdayEventsForInstitutions",
            start=now.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            end=end.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            **{"instCodes[]": inst_codes},
        )
        data = response.get("data") or {}
        if isinstance(data, list):
            return data
        return data.get("birthdayEvents") or data.get("events") or []

    def get_docendo_weekplan(self) -> list[Any]:
        state = self._authorized_state()
        token = self.get_widget_token("0057")
        if not token:
            return []
        week = datetime.now(timezone.utc).strftime("%Y-W%V")
        url = (
            f"{DOCENDO_API}/weekplan?group=undefined"
            f"&currentWeekNumber={urllib.parse.quote(week)}"
            f"&userProfile=guardian"
        )
        response = self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={
                "Authorization": token,
                "Accept": "application/json, text/plain, */*",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )
        return (response.get("data") or {}).get("weekPlans") or []

    def get_meebook_reading_books(self) -> list[Any]:
        state = self._authorized_state()
        token = self.get_widget_token("0003")
        if not token:
            return []
        context = self.get_context()
        guardian_user_id = self._guardian_user_id(context)
        child_user_ids: list[str] = []
        institution_codes: list[str] = []
        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                code = str(inst.get("institutionCode", ""))
                if code and code not in institution_codes:
                    institution_codes.append(code)
            for child in profile.get("children", []) or []:
                uid = str(child.get("userId", ""))
                if uid and uid not in child_user_ids:
                    child_user_ids.append(uid)
        week = datetime.now(timezone.utc).strftime("%Y-W%V")
        child_filter = "&childFilter[]=".join(quote(uid) for uid in child_user_ids)
        institution_filter = "&institutionFilter[]=".join(quote(code) for code in institution_codes)
        url = (
            f"{MEEBOOK_API}/relatedweeklybook/all?currentWeekNumber={urllib.parse.quote(week)}"
            f"&userProfile=guardian"
            f"&childFilter[]={child_filter}"
            f"&institutionFilter[]={institution_filter}"
        )
        response = self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={
                "Accept": "application/json",
                "Authorization": token,
                "sessionuuid": guardian_user_id,
                "x-version": "1.0",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )
        return response if isinstance(response, list) else []

    def get_meebook_notifications(self) -> list[Any]:
        state = self._authorized_state()
        token = self.get_widget_token("0119")
        if not token:
            return []
        context = self.get_context()
        guardian_user_id = self._guardian_user_id(context)
        child_user_ids: list[str] = []
        institution_codes: list[str] = []
        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                code = str(inst.get("institutionCode", ""))
                if code and code not in institution_codes:
                    institution_codes.append(code)
            for child in profile.get("children", []) or []:
                uid = str(child.get("userId", ""))
                if uid and uid not in child_user_ids:
                    child_user_ids.append(uid)
        week = datetime.now(timezone.utc).strftime("%Y-W%V")
        child_filter = "&childFilter[]=".join(quote(uid) for uid in child_user_ids)
        institution_filter = "&institutionFilter[]=".join(quote(code) for code in institution_codes)
        url = (
            f"{MEEBOOK_API}/relatednotifications?currentWeekNumber={urllib.parse.quote(week)}"
            f"&userProfile=guardian"
            f"&childFilter[]={child_filter}"
            f"&institutionFilter[]={institution_filter}"
        )
        response = self._request_json(
            "GET",
            url,
            state=state,
            extra_headers={
                "Accept": "application/json",
                "Authorization": token,
                "sessionuuid": guardian_user_id,
                "x-version": "1.0",
                "Origin": "https://www.aula.dk",
                "Referer": "https://www.aula.dk/",
            },
        )
        if isinstance(response, list):
            return response
        return (response.get("notifications") or {}).get("items") or []

    def _try(self, fn: Any, default: Any, *args: Any, **kwargs: Any) -> Any:
        try:
            return fn(*args, **kwargs)
        except Exception as exc:
            print(f"[aula-mcp] optional data source failed: {exc}", file=sys.stderr)
            return default

    def build_overview_snapshot(self, days_ahead: int = 14) -> dict[str, Any]:
        context = self.get_context()
        provider_support = self._provider_support(context)
        now = datetime.now(timezone.utc)
        end = now + timedelta(days=days_ahead)
        week = now.strftime("%Y-W%V")

        children: list[dict[str, Any]] = []
        child_user_ids: list[str] = []
        child_profile_ids: list[str] = []
        institution_codes: list[str] = []
        institution_profile_ids: list[str] = []
        guardian_user_id = self._guardian_user_id(context)

        for profile in context.profiles:
            for inst in profile.get("institutionProfiles", []) or []:
                code = str(inst.get("institutionCode", ""))
                if code and code not in institution_codes:
                    institution_codes.append(code)
                inst_id = str(inst.get("id", ""))
                if inst_id and inst_id not in institution_profile_ids:
                    institution_profile_ids.append(inst_id)
            for child in profile.get("children", []) or []:
                child_id = str(child.get("id"))
                user_id = str(child.get("userId"))
                child_profile_ids.append(child_id)
                child_user_ids.append(user_id)
                if child_id and child_id not in institution_profile_ids:
                    institution_profile_ids.append(child_id)
                children.append(
                    {
                        "child_id": child_id,
                        "user_id": user_id,
                        "name": child.get("name"),
                        "institution": ((child.get("institutionProfile") or {}).get("institutionName")),
                        "main_group_name": ((child.get("institutionProfile") or {}).get("mainGroupName")),
                        "daily_overview": self._try(lambda cid=child_id: self.get_daily_overview(cid).get("data") or [], []),
                    }
                )

        threads = self._try(lambda: self.get_threads().get("data") or {}, {})
        calendar = self._try(lambda: self.get_calendar_events(child_profile_ids, now, end).get("data") or [], []) if child_profile_ids else []

        weekplans: dict[str, Any] = {}
        mu_opgaver: dict[str, Any] = {}
        huskelisten: Any = []
        meebook: Any = []
        easyiq: dict[str, Any] = {}
        easyiq_links: dict[str, Any] = {}

        if guardian_user_id and child_user_ids and institution_codes:
            weekplans = self._try(self.get_minuddannelse_weekplans, {}, guardian_user_id, child_user_ids, institution_codes, week)
            mu_opgaver = self._try(self.get_mu_opgaver, {}, guardian_user_id, child_user_ids, week)
            huskelisten = self._try(self.get_huskelisten, [], guardian_user_id, child_user_ids, institution_codes, days_ahead)
            meebook = self._try(self.get_meebook_weekplan, [], guardian_user_id, child_user_ids, institution_codes, week)
            easyiq_links = self._try(self.get_easyiq_links, {}, guardian_user_id, child_user_ids, institution_codes, week)
            for child in children:
                if child["user_id"]:
                    easyiq[child["user_id"]] = self._try(self.get_easyiq_weekplan, {}, guardian_user_id, child["user_id"], institution_codes, week)

        posts = self._try(self.get_posts, [])
        notifications = self._try(self.get_notifications, [])
        important_dates = self._try(self.get_important_dates, [])
        birthdays = self._try(self.get_birthday_events, [])
        docendo = self._try(self.get_docendo_weekplan, [])
        meebook_books = self._try(self.get_meebook_reading_books, [])
        meebook_notifications = self._try(self.get_meebook_notifications, [])

        return {
            "profiles": context.profiles,
            "profile_context": context.profile_context,
            "available_widgets": sorted(self._configured_widget_ids(context)),
            "provider_support": provider_support,
            "children": children,
            "threads": threads,
            "calendar": calendar,
            "weekplans": weekplans,
            "mu_opgaver": mu_opgaver,
            "huskelisten": huskelisten,
            "meebook": meebook,
            "easyiq": easyiq,
            "easyiq_links": easyiq_links,
            "posts": posts,
            "notifications": notifications,
            "important_dates": important_dates,
            "birthdays": birthdays,
            "docendo": docendo,
            "meebook_books": meebook_books,
            "meebook_notifications": meebook_notifications,
            "generated_at": now.replace(microsecond=0).isoformat(),
            "days_ahead": days_ahead,
        }
