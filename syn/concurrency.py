"""Shared concurrency settings for independent audit work."""
import os


def audit_worker_count(llm=None):
    """Return a conservative per-audit worker count, overridable in .env."""
    local_model = bool(getattr(llm, "supports_json_schema", False))
    default = 3 if local_model else 6
    try:
        requested = int(os.getenv("SYN_AUDIT_WORKERS", str(default)))
    except (TypeError, ValueError):
        requested = default
    return max(1, min(8, requested))
