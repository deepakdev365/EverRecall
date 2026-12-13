import os
import re
import socket
from functools import lru_cache

import tiktoken

from app.core.logging import get_logger

logger = get_logger(__name__)


def _tiktoken_cache_or_reachable() -> bool:
    cache_dir = os.environ.get("TIKTOKEN_CACHE_DIR") or os.path.join(
        os.path.expanduser("~"), ".cache", "tiktoken"
    )
    if os.path.isdir(cache_dir) and any(os.scandir(cache_dir)):
        return True
    try:
        with socket.create_connection(("openaipublic.blob.core.windows.net", 443), timeout=1.5):
            return True
    except OSError:
        return False


@lru_cache(maxsize=4)
def _get_encoding(encoding_name: str = "cl100k_base"):
    if not _tiktoken_cache_or_reachable():
        logger.info("tiktoken remote host unreachable; using deterministic subword estimator")
        return None
    try:
        return tiktoken.get_encoding(encoding_name)
    except Exception as exc:
        logger.warning("tiktoken encoding '%s' unavailable (%s); using local subword estimator", encoding_name, exc)
        return None


def count_tokens(text: str) -> int:
    """Count tokens using tiktoken cl100k_base when cached/reachable, else a deterministic subword estimator."""
    if not text:
        return 0
    enc = _get_encoding()
    if enc is not None:
        return len(enc.encode(text))
    pieces = re.findall(r"[A-Za-z0-9_]+|[^\sA-Za-z0-9_]", text)
    return max(1, int(round(len(pieces) * 1.15)))


def count_messages_tokens(messages: list[dict[str, str]]) -> int:
    """Estimate chat-format token count including per-message framing overhead."""
    total = 3
    for msg in messages:
        total += 4
        total += count_tokens(msg.get("role", ""))
        total += count_tokens(msg.get("content", ""))
    return total
