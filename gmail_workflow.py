import os
from functools import lru_cache
from datetime import date, datetime, time, timedelta, timezone
from calendar import monthrange
from pydantic import BaseModel, Field, model_validator
from langsmith import traceable
from tracing import TRACING_ENABLED, client

from email_body import GmailMessage, compact_message, summarize_message

@lru_cache(maxsize=1)
def composio_client():
    # Import lazily so the existing RAG path remains usable without Composio.
    from composio import Composio

    return Composio(api_key=os.environ["COMPOSIO_API_KEY"])


@traceable(name="composio_gmail", client=client, enabled=TRACING_ENABLED, run_type="tool")
def gmail_execute(action: str, arguments: dict) -> dict:
    allowed = {"GMAIL_FETCH_EMAILS", "GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID"}
    if action not in allowed:
        raise ValueError("Unsupported Gmail action.")
    result = composio_client().tools.execute(
        action,
        user_id=os.environ["COMPOSIO_USER_ID"],
        arguments=arguments,
        version=os.environ["COMPOSIO_GMAIL_VERSION"],
    )
    if not result.get("successful"):
        raise RuntimeError("Gmail request failed. Check the Composio connection.")
    return result.get("data") or {}


class GmailSearchFilters(BaseModel):
    """Gmail filters. Dates are inclusive UTC calendar dates."""
    query: str = ""
    sender: str | None = None
    subject: str | None = None
    label: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    last_days: int | None = Field(default=None, ge=1, le=3650)
    last_months: int | None = Field(default=None, ge=1, le=120)
    unread: bool | None = None
    has_attachment: bool | None = None
    include_spam_trash: bool = False
    page_token: str | None = None
    max_pages: int = Field(default=1, ge=1, le=10)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValueError("start_date must be on or before end_date")
        if self.last_days and self.last_months:
            raise ValueError("Use last_days or last_months, not both")
        if (self.last_days or self.last_months) and (self.start_date or self.end_date):
            raise ValueError("Use a relative range or a date range, not both")
        return self


def build_gmail_query(filters: GmailSearchFilters) -> str:
    parts = [filters.query.strip()] if filters.query.strip() else []
    for operator, value in (("from", filters.sender), ("subject", filters.subject),
                            ("label", filters.label)):
        if value:
            escaped = value.replace("\\", "\\\\").replace('"', '\\"')
            parts.append(f'{operator}:"{escaped}"')
    start, end = filters.start_date, filters.end_date
    if filters.last_days:
        end = datetime.now(timezone.utc).date()
        start = end - timedelta(days=filters.last_days - 1)
    if filters.last_months:
        end = datetime.now(timezone.utc).date()
        month_index = end.year * 12 + end.month - 1 - filters.last_months
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        start = date(year, month, min(end.day, monthrange(year, month)[1]))
    # Gmail accepts epoch seconds, avoiding Gmail's date-string timezone rules.
    if start:
        timestamp = int(datetime.combine(start, time.min, timezone.utc).timestamp())
        parts.append(f"after:{timestamp - 1}")
    if end:
        timestamp = int(datetime.combine(end + timedelta(days=1), time.min, timezone.utc).timestamp())
        parts.append(f"before:{timestamp}")
    if filters.unread is not None:
        parts.append("is:unread" if filters.unread else "is:read")
    if filters.has_attachment is not None:
        parts.append("has:attachment" if filters.has_attachment else "-has:attachment")
    return " ".join(parts)


def _next_page_token(node):
    if isinstance(node, dict):
        token = node.get("nextPageToken") or node.get("next_page_token")
        if isinstance(token, str) and token:
            return token
        for key in ("data", "response", "results", "data_preview"):
            if key in node and (token := _next_page_token(node[key])):
                return token
    elif isinstance(node, list):
        for item in node:
            if token := _next_page_token(item):
                return token
    return None


def gmail_search(filters: GmailSearchFilters) -> dict:
    query = build_gmail_query(filters)
    token = filters.page_token
    seen_tokens = {token} if token else set()
    messages = {}
    pages = 0

    def collect(node):
        if isinstance(node, dict):
            if isinstance(node.get("messages"), list):
                for message in node["messages"]:
                    if isinstance(message, dict) and (message.get("messageId") or message.get("id")):
                        summary = summarize_message(message).model_dump(exclude_none=True)
                        messages[summary["message_id"]] = summary
            for key, value in node.items():
                if key != "messages":
                    collect(value)
        elif isinstance(node, list):
            for value in node:
                collect(value)

    for _ in range(filters.max_pages):
        arguments = {
            "user_id": "me", "query": query, "max_results": 20,
            "include_spam_trash": filters.include_spam_trash,
            "include_payload": False, "verbose": False,
        }
        if token:
            arguments["page_token"] = token
        data = gmail_execute("GMAIL_FETCH_EMAILS", arguments)
        collect(data)
        pages += 1
        token = _next_page_token(data)
        if not token:
            break
        if token in seen_tokens:
            raise RuntimeError("Gmail returned a repeated page token.")
        seen_tokens.add(token)

    return {"messages": list(messages.values()), "next_page_token": token,
            "pages_read": pages, "query_used": query}


def gmail_read(message_id: str) -> GmailMessage:
    data = gmail_execute("GMAIL_FETCH_MESSAGE_BY_MESSAGE_ID", {
        "user_id": "me", "message_id": message_id, "format": "full",
    })
    return compact_message({"data": data}, message_id=message_id)
