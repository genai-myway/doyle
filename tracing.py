"""Optional LangSmith tracing for direct integration calls."""

import logging
import os

from langsmith import Client

TRACING_ENABLED = os.getenv("LANGSMITH_TRACING", "false").lower() == "true"
client = Client() if TRACING_ENABLED else None


def flush_traces():
    if not TRACING_ENABLED:
        return
    try:
        from langchain_core.tracers.langchain import wait_for_all_tracers

        if client is not None:
            client.flush(timeout=5)
        wait_for_all_tracers()
    except Exception:
        logging.getLogger(__name__).warning("LangSmith trace flush failed")
