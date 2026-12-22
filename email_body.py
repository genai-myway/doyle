"""Extract readable text from an email's HTML body."""

from html.parser import HTMLParser
import base64
import binascii
import json
import re
from typing import Any
from email.utils import parseaddr
from pydantic import BaseModel, Field


class _EmailHTMLParser(HTMLParser):
    _ignored = {"head", "script", "style", "noscript", "svg"}
    _blocks = {"p", "div", "h1", "h2", "h3", "h4", "li", "tr", "td", "br"}
    _void = {"area", "base", "br", "col", "embed", "hr", "img", "input",
             "link", "meta", "param", "source", "track", "wbr"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.stack: list[tuple[str, bool]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        style = re.sub(r"\s+", "", attributes.get("style") or "").lower()
        hidden = (
            bool(self.stack and self.stack[-1][1])
            or tag in self._ignored
            or "hidden" in attributes
            or (attributes.get("aria-hidden") or "").lower() == "true"
            or "display:none" in style
            or "visibility:hidden" in style
            or "mso-hide:all" in style
        )
        if not hidden and tag in self._blocks:
            self.parts.append("\n")
        if tag not in self._void:
            self.stack.append((tag, hidden))

    def handle_endtag(self, tag: str) -> None:
        for index in range(len(self.stack) - 1, -1, -1):
            if self.stack[index][0] == tag:
                hidden = self.stack[index][1]
                del self.stack[index:]
                if not hidden and tag in self._blocks:
                    self.parts.append("\n")
                break

    def handle_data(self, data: str) -> None:
        if not self.stack or not self.stack[-1][1]:
            self.parts.append(data)


def extract_email_text(html: str, *, strip_footer: bool = True) -> str:
    """Return readable text from HTML, removing common email layout noise.

    Link labels are preserved. Recognizable trailing feedback/legal sections
    can be removed. Footer detection is heuristic.
    """
    parser = _EmailHTMLParser()
    parser.feed(html)
    parser.close()
    text = re.sub(r"[\u200b-\u200f\u2060\ufeff\u00ad]", "", "".join(parser.parts))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    lines = [line for line in lines if line]
    if strip_footer:
        for index, line in enumerate(lines):
            marker = line.casefold()
            if (
                index >= len(lines) // 2
                and marker in {"was this email useful?", "was this email helpful?"}
            ):
                lines = lines[:index]
                break
    return "\n".join(lines)


def _mime_body(payload: Any) -> tuple[str, str] | None:
    """Find a text body in Gmail's parsed MIME payload."""
    if not isinstance(payload, dict):
        return None
    if payload.get("filename"):
        return None
    mime = payload.get("mimeType")
    data = (payload.get("body") or {}).get("data")
    if mime in {"text/plain", "text/html"} and isinstance(data, str) and data:
        try:
            decoded = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
            return mime, decoded.decode("utf-8", errors="replace")
        except (ValueError, binascii.Error):
            return None
    candidates = [
        body for part in payload.get("parts", [])
        if (body := _mime_body(part)) is not None
    ]
    return next((body for body in candidates if body[0] == "text/plain"),
                candidates[0] if candidates else None)


def _message_object(value: Any, message_id: str | None) -> dict | None:
    """Unwrap known Composio response containers without traversing email content."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, TypeError):
            return None
    if isinstance(value, list):
        return next((message for item in value
                     if (message := _message_object(item, message_id)) is not None), None)
    if not isinstance(value, dict):
        return None
    candidate_id = value.get("messageId") or value.get("id")
    if (isinstance(candidate_id, str)
            and (message_id is None or candidate_id == message_id)
            and ("messageText" in value or "payload" in value)):
        return value
    for key in ("data", "message", "messages", "response", "results", "data_preview"):
        if key in value:
            message = _message_object(value[key], message_id)
            if message is not None:
                return message
    return None


class GmailSummary(BaseModel):
    """Metadata returned by Gmail search, without message bodies."""
    message_id: str
    thread_id: str | None = None
    sender_email: str | None = None
    sender_name: str | None = None
    subject: str | None = None
    date: str | None = None
    labels: list[str] = Field(default_factory=list)


def summarize_message(message: dict) -> GmailSummary:
    payload = message.get("payload") or {}
    headers = {
        str(header.get("name", "")).lower(): header.get("value")
        for header in payload.get("headers", []) if isinstance(header, dict)
    }
    sender = message.get("sender") or headers.get("from") or ""
    name, address = parseaddr(sender) if isinstance(sender, str) else ("", "")
    return GmailSummary(
        message_id=message.get("messageId") or message.get("id"),
        thread_id=message.get("threadId"),
        sender_email=address or None,
        sender_name=name or None,
        subject=message.get("subject") or headers.get("subject"),
        date=message.get("messageTimestamp") or headers.get("date"),
        labels=message.get("labelIds") or [],
    )


class GmailMessage(BaseModel):
    """The only email fields exposed to the agent."""
    message_id: str
    thread_id: str | None = None
    sender_email: str | None = None
    sender_name: str | None = None
    subject: str | None = None
    date: str | None = None
    labels: list[str] = Field(default_factory=list)
    body: str


def compact_message(result: Any, *, message_id: str | None = None) -> GmailMessage:
    """Extract metadata and readable body, excluding raw MIME and attachments."""
    if not isinstance(result, dict):
        raise ValueError("Expected a Gmail message response object.")
    if result.get("successful") is False or result.get("error"):
        raise RuntimeError("Gmail fetch failed.")
    message = _message_object(result, message_id)
    if message is None:
        raise ValueError("Gmail response contains no readable message. Fetch with format='full'.")

    body = message.get("messageText")
    if isinstance(body, str) and body.strip():
        if re.search(r"<!doctype\s+html|<html\b|<body\b|<div\b|<p\b", body, re.I):
            body = extract_email_text(body)
    else:
        mime_body = _mime_body(message.get("payload"))
        if mime_body is None:
            raise ValueError("Gmail response contains no readable message body.")
        mime, body = mime_body
        if mime == "text/html":
            body = extract_email_text(body)

    payload = message.get("payload") or {}
    headers = {
        str(header.get("name", "")).lower(): header.get("value")
        for header in payload.get("headers", []) if isinstance(header, dict)
    }
    sender = message.get("sender") or headers.get("from") or ""
    name, address = parseaddr(sender) if isinstance(sender, str) else ("", "")
    identifier = message.get("messageId") or message.get("id")
    if not identifier:
        raise ValueError("Gmail response contains no message ID.")
    # Normalize whitespace in plain text while retaining paragraph breaks.
    body = "\n".join(" ".join(line.split()) for line in body.splitlines()).strip()
    return GmailMessage(
        message_id=identifier,
        thread_id=message.get("threadId"),
        sender_email=address or None,
        sender_name=name or None,
        subject=message.get("subject") or headers.get("subject"),
        date=message.get("messageTimestamp") or headers.get("date"),
        labels=message.get("labelIds") or [],
        body=body,
    )
