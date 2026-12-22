import io
import json
import os
import urllib.request
from html import escape
from html.parser import HTMLParser

from botocore.exceptions import ClientError
from rag_config import BOT_TOKEN, BUCKET, KB_ID, DATA_SOURCE_ID, s3, bedrock_agent


def telegram_call(method: str, payload: dict) -> dict:
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


class _VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


class _TelegramHTML(HTMLParser):
    """Keep only formatting supported by the assistant's response contract."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.open_tags = []

    def handle_starttag(self, tag, attrs):
        if tag not in {"b", "i", "code"}:
            return
        # Telegram does not allow code formatting inside other entities.
        if "code" in self.open_tags or (tag == "code" and self.open_tags):
            return
        self.parts.append(f"<{tag}>")
        self.open_tags.append(tag)

    def handle_endtag(self, tag):
        if tag not in self.open_tags:
            return
        while self.open_tags:
            current = self.open_tags.pop()
            self.parts.append(f"</{current}>")
            if current == tag:
                break

    def handle_data(self, data):
        self.parts.append(escape(data, quote=False))

    def result(self):
        return "".join(self.parts + [f"</{tag}>" for tag in reversed(self.open_tags)])


def normalize_telegram_html(text: str) -> str:
    parser = _TelegramHTML()
    parser.feed(text)
    parser.close()
    return parser.result()


def remove_trailing_fact_metadata(text: str) -> str:
    """Remove an accidentally appended copy-button list already shown in the answer."""
    for index in reversed([i for i, char in enumerate(text) if char == "["]):
        try:
            items = json.loads(text[index:])
        except json.JSONDecodeError:
            continue
        if not isinstance(items, list) or not items:
            continue
        if not all(isinstance(item, dict) and set(item) == {"label", "value"}
                   and isinstance(item["label"], str) and isinstance(item["value"], str)
                   and item["value"].strip() for item in items):
            continue
        parser = _VisibleText()
        parser.feed(text[:index])
        parser.close()
        visible = "".join(parser.parts)
        if all(item["value"].strip() in visible for item in items):
            return text[:index].rstrip()
    return text


def copy_keyboard(answer: str, facts: list[dict]) -> dict | None:
    """Build copy buttons for distinct values actually present in the answer."""
    parser = _VisibleText()
    parser.feed(answer)
    visible = "".join(parser.parts)
    rows = []
    seen = set()
    for fact in facts:
        value = fact["value"].strip()
        label = fact["label"].strip()
        if not label or not 1 <= len(value) <= 256 or value not in visible or value in seen:
            continue
        seen.add(value)
        rows.append([{"text": f"Copy {label[:48]}", "copy_text": {"text": value}}])
    return {"inline_keyboard": rows} if rows else None


def send_telegram(chat_id: str, text: str, facts: list[dict] | None = None) -> None:
    formatted = normalize_telegram_html(text)
    if len(formatted) > 4096:
        # Truncating HTML can cut an entity or closing tag in half.
        parser = _VisibleText()
        parser.feed(formatted)
        parser.close()
        plain = "".join(parser.parts)[:4096]
        payload = {"chat_id": chat_id, "text": plain}
        keyboard_text = escape(plain, quote=False)
    else:
        payload = {"chat_id": chat_id, "text": formatted, "parse_mode": "HTML"}
        keyboard_text = formatted
    keyboard = copy_keyboard(keyboard_text, facts or [])
    if keyboard:
        payload["reply_markup"] = keyboard
    telegram_call("sendMessage", payload)


def upload_telegram_file(file_id: str, filename: str) -> str:
    info = telegram_call("getFile", {"file_id": file_id})
    file_path = info["result"]["file_path"]
    dl_url = f"https://api.telegram.org/file/bot{BOT_TOKEN}/{file_path}"
    with urllib.request.urlopen(dl_url, timeout=30) as resp:
        data = resp.read()

    safe_name = os.path.basename(filename)
    key = f"personal-docs/{safe_name}"
    s3.upload_fileobj(io.BytesIO(data), BUCKET, key)

    try:
        bedrock_agent.start_ingestion_job(
            knowledgeBaseId=KB_ID,
            dataSourceId=DATA_SOURCE_ID,
        )
        return f"{key} (sync started)"
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "ConflictException":
            return f"{key} (sync already in progress)"
        raise


