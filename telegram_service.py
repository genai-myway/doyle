import io
import json
import os
import urllib.request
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
    payload = {"chat_id": chat_id, "text": text[:4096], "parse_mode": "HTML"}
    keyboard = copy_keyboard(payload["text"], facts or [])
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


