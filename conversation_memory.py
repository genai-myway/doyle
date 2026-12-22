"""DynamoDB-backed Telegram conversation history."""

import os
import time
from functools import lru_cache

import boto3
from botocore.exceptions import ClientError

def _max_messages() -> int:
    try:
        value = int(os.environ.get("MAX_MESSAGES", "20"))
    except ValueError:
        raise ValueError("MAX_MESSAGES must be a positive integer") from None
    if value < 1:
        raise ValueError("MAX_MESSAGES must be a positive integer")
    return value


TTL_SECONDS = 30 * 24 * 60 * 60


@lru_cache(maxsize=1)
def history_table():
    return boto3.resource("dynamodb").Table(os.environ["HISTORY_TABLE"])


def load_history(chat_id: str) -> tuple[list[dict], int | None]:
    item = history_table().get_item(
        Key={"chat_id": str(chat_id)}, ConsistentRead=True
    ).get("Item")
    if not item:
        return [], None
    revision = int(item["revision"])
    if int(item.get("expires_at", 0)) <= int(time.time()):
        return [], revision
    messages = [
        {"role": m["role"], "content": m["content"]}
        for m in item.get("messages", [])
        if m.get("role") in {"user", "assistant"} and isinstance(m.get("content"), str)
    ]
    return messages[-_max_messages():], revision


def _clip_text(text: str) -> str:
    # DynamoDB items have a 400 KiB limit; bound UTF-8 bytes per message.
    return text.encode("utf-8")[:12000].decode("utf-8", errors="ignore")


def save_turn(chat_id: str, question: str, answer: str,
              history: list[dict], revision: int | None) -> None:
    # Retry only the append if another invocation saved a turn meanwhile.
    for _ in range(4):
        messages = (history + [
            {"role": "user", "content": _clip_text(question)},
            {"role": "assistant", "content": _clip_text(answer)},
        ])[-_max_messages():]
        # Leave room for DynamoDB attribute names and metadata.
        size = sum(len(m["content"].encode("utf-8")) + 32 for m in messages)
        while messages and size > 390 * 1024:
            removed = messages.pop(0)
            size -= len(removed["content"].encode("utf-8")) + 32
        request = {
            "Item": {
                "chat_id": str(chat_id),
                "messages": messages,
                "revision": (revision or 0) + 1,
                "expires_at": int(time.time()) + TTL_SECONDS,
            },
        }
        if revision is None:
            request["ConditionExpression"] = "attribute_not_exists(chat_id)"
        else:
            request["ConditionExpression"] = "#rev = :rev"
            request["ExpressionAttributeNames"] = {"#rev": "revision"}
            request["ExpressionAttributeValues"] = {":rev": revision}
        try:
            history_table().put_item(**request)
            return
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
            history, revision = load_history(chat_id)
    raise RuntimeError("Conversation changed repeatedly; please retry.")
