import os
import boto3

s3 = boto3.client("s3")
bedrock_agent = boto3.client("bedrock-agent")
bedrock_runtime = boto3.client("bedrock-agent-runtime")

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
ALLOWED_CHAT_ID = str(os.environ["ALLOWED_CHAT_ID"])
WEBHOOK_SECRET = os.environ["WEBHOOK_SECRET"]
KB_ID = os.environ["KNOWLEDGE_BASE_ID"]
BUCKET = os.environ["S3_BUCKET_NAME"]
DATA_SOURCE_ID = os.environ["DATA_SOURCE_ID"]

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-haiku-5-5")


