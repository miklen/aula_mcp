from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, unquote, urlsplit


@dataclass(frozen=True)
class AttachmentResource:
    parent_type: str
    attachment_id: str
    post_id: str | None = None
    thread_id: str | None = None
    message_id: str | None = None


def attachment_descriptor(attachment: Any, **provenance: Any) -> dict[str, Any] | None:
    if not isinstance(attachment, dict):
        return None
    raw_id = attachment.get("id")
    if raw_id is None or str(raw_id) == "":
        return None
    attachment_id = str(raw_id)
    file_metadata = attachment.get("file")
    if not isinstance(file_metadata, dict):
        file_metadata = {}
    file_name = attachment.get("name") or file_metadata.get("name")
    file_name = str(file_name) if file_name not in {None, ""} else None

    parent_type = provenance.get("parent_type")
    if parent_type == "post":
        post_id = _required_id(provenance.get("post_id"), "post_id")
        resource_uri = _resource_uri("post", post_id, attachment_id)
    elif parent_type == "message":
        thread_id = _required_id(provenance.get("thread_id"), "thread_id")
        message_id = _required_id(provenance.get("message_id"), "message_id")
        resource_uri = _resource_uri("message", thread_id, message_id, attachment_id)
    else:
        raise ValueError("Unsupported attachment parent type")

    return {
        "id": attachment_id,
        "file_name": file_name,
        "mime_type": "application/octet-stream",
        "size_bytes": None,
        "resource_uri": resource_uri,
    }


def attachment_descriptors(attachments: Any, **provenance: Any) -> list[dict[str, Any]]:
    if not isinstance(attachments, list):
        return []
    descriptors: list[dict[str, Any]] = []
    for attachment in attachments:
        try:
            descriptor = attachment_descriptor(attachment, **provenance)
        except ValueError:
            descriptor = None
        if descriptor is not None:
            descriptors.append(descriptor)
    return descriptors


def parse_attachment_uri(uri: str) -> AttachmentResource:
    if not isinstance(uri, str):
        raise ValueError("Attachment resource URI must be a string")
    parsed = urlsplit(uri)
    if parsed.scheme != "aula" or parsed.netloc != "attachments" or parsed.query or parsed.fragment:
        raise ValueError("Unsupported attachment resource URI")
    encoded_parts = parsed.path.removeprefix("/").split("/")
    if encoded_parts[0] == "post" and len(encoded_parts) == 3:
        post_id, attachment_id = (_decode_id(value) for value in encoded_parts[1:])
        return AttachmentResource("post", attachment_id, post_id=post_id)
    if encoded_parts[0] == "message" and len(encoded_parts) == 4:
        thread_id, message_id, attachment_id = (_decode_id(value) for value in encoded_parts[1:])
        return AttachmentResource(
            "message",
            attachment_id,
            thread_id=thread_id,
            message_id=message_id,
        )
    raise ValueError("Unsupported attachment resource URI")


def decorate_post(post: dict[str, Any]) -> dict[str, Any]:
    decorated = dict(post)
    raw_attachments = post.get("attachments")
    decorated["attachment_count"] = len(raw_attachments) if isinstance(raw_attachments, list) else 0
    decorated["attachments"] = attachment_descriptors(
        raw_attachments,
        parent_type="post",
        post_id=post.get("id"),
    )
    return decorated


def decorate_message(message: dict[str, Any], *, thread_id: Any) -> dict[str, Any]:
    decorated = dict(message)
    decorated["attachments"] = attachment_descriptors(
        message.get("attachments"),
        parent_type="message",
        thread_id=thread_id,
        message_id=message.get("id"),
    )
    return decorated


def decorate_thread_messages(payload: dict[str, Any], *, thread_id: Any) -> dict[str, Any]:
    decorated = dict(payload)
    data = payload.get("data")
    if isinstance(data, list):
        decorated["data"] = [
            decorate_message(message, thread_id=thread_id)
            if isinstance(message, dict)
            else message
            for message in data
        ]
        return decorated
    if not isinstance(data, dict):
        return decorated
    decorated_data = dict(data)
    for field in ("messages", "items"):
        messages = data.get(field)
        if isinstance(messages, list):
            decorated_data[field] = [
                decorate_message(message, thread_id=thread_id)
                if isinstance(message, dict)
                else message
                for message in messages
            ]
            break
    decorated["data"] = decorated_data
    return decorated


def _required_id(value: Any, name: str) -> str:
    if value is None or str(value) == "":
        raise ValueError(f"{name} is required")
    return str(value)


def _resource_uri(parent_type: str, *identifiers: str) -> str:
    encoded = "/".join(quote(value, safe="") for value in identifiers)
    return f"aula://attachments/{parent_type}/{encoded}"


def _decode_id(value: str) -> str:
    if not value:
        raise ValueError("Attachment resource identifiers cannot be empty")
    try:
        decoded = unquote(value, errors="strict")
    except UnicodeDecodeError as exc:
        raise ValueError("Attachment resource identifier is malformed") from exc
    if not decoded or quote(decoded, safe="") != value:
        raise ValueError("Attachment resource identifier is not canonically encoded")
    return decoded
