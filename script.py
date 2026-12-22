"""Lambda entry point for Telegram and the document assistant."""

import json
import time

from rag_config import ALLOWED_CHAT_ID, WEBHOOK_SECRET
from telegram_service import (
    normalize_telegram_html, remove_trailing_fact_metadata, send_telegram, upload_telegram_file,
)

def handle_telegram(event, context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-telegram-bot-api-secret-token") != WEBHOOK_SECRET:
        return {"statusCode": 403, "body": "Forbidden"}

    body = json.loads(event.get("body") or "{}")
    message = body.get("message") or {}
    chat_id = str((message.get("chat") or {}).get("id", ""))
    if chat_id != ALLOWED_CHAT_ID:
        return {"statusCode": 200, "body": "Ignored"}

    try:
        if message.get("document"):
            doc = message["document"]
            status = upload_telegram_file(
                doc["file_id"], doc.get("file_name") or f"doc_{int(time.time())}.pdf"
            )
            send_telegram(chat_id, f"Uploaded: {status}")
            return {"statusCode": 200, "body": "ok"}

        if message.get("photo"):
            photo = message["photo"][-1]
            status = upload_telegram_file(photo["file_id"], f"scan_{int(time.time())}.jpg")
            send_telegram(chat_id, f"Uploaded: {status}")
            return {"statusCode": 200, "body": "ok"}

        user_text = (message.get("text") or "").strip()
        if not user_text:
            return {"statusCode": 200, "body": "Ignored"}

        from agent_service import run_agent
        from conversation_memory import load_history, save_turn

        history, revision = load_history(chat_id)
        answer = run_agent(user_text, history)
        formatted = normalize_telegram_html(remove_trailing_fact_metadata(answer.answer))
        save_turn(chat_id, user_text, formatted, history, revision)
        send_telegram(chat_id, formatted, [fact.model_dump() for fact in answer.facts])
    except Exception as exc:
        send_telegram(chat_id, f"Error: {exc}")
    return {"statusCode": 200, "body": "ok"}


def lambda_handler(event, context):
    try:
        return handle_telegram(event, context)
    finally:
        from tracing import flush_traces

        flush_traces()
