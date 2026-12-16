"""Optional Redis storage for the single-user launcher. Cache failure never blocks a live run."""
import hashlib
import json
import math
import os
import secrets
import threading
from collections import Counter
from functools import lru_cache

_LOCK = threading.Lock()
_counts = Counter()


def judge_mode():
    return os.getenv("JUDGE_MODE", "").strip().lower() in {"1", "true", "yes", "on"}


def enabled():
    return bool(os.getenv("REDIS_URL", "").strip()) and not judge_mode()


@lru_cache(maxsize=1)
def _client(url):
    from redis import Redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry

    return Redis.from_url(url, socket_connect_timeout=0.25, socket_timeout=0.25,
                          retry=Retry(NoBackoff(), 0), max_connections=12)


_RUNTIME_ID = secrets.token_hex(16)


def _name(key):
    # Workers with unrelated keys must not overwrite each other.
    namespace = hashlib.sha256((os.getenv("ANSWER_CACHE_KEY") or _RUNTIME_ID).encode()).hexdigest()[:20]
    return f"bima:v1:{namespace}:{key}"


@lru_cache(maxsize=1)
def _cipher():
    from cryptography.fernet import Fernet
    # The default is private to this launcher lifetime, even on a shared Redis.
    return Fernet(os.getenv("ANSWER_CACHE_KEY") or Fernet.generate_key())


def record(event, amount=1):
    with _LOCK:
        _counts[event] += amount


def record_hit(hit):
    record("hits")
    record("tokens_saved", hit["tokens_in"] + hit["tokens_out"])
    try:
        rates = json.loads(os.getenv("CACHE_PRICES_USD", "{}"))[hit["model"]]
        cached = min(hit["tokens_in"], hit.get("tokens_cached", 0))
        cost = ((hit["tokens_in"] - cached) * float(rates["input"]) + hit["tokens_out"] * float(rates["output"])
                + (cached * float(rates["cached"]) if cached else 0)) / 1_000_000
        if math.isfinite(cost) and cost >= 0:
            record("estimated_usd", cost)
            record("priced_hits")
    except (KeyError, TypeError, ValueError, OverflowError):
        pass  # never invent a price for a model without configured rates


def stats():
    status = "judge" if judge_mode() else "local"
    if enabled():
        try:
            _cipher()
            status = "redis" if _client(os.environ["REDIS_URL"]).ping() else "offline"
        except Exception:
            status = "offline"
    with _LOCK:
        return dict(_counts, backend=status)


def read(key, ttl):
    if not enabled():
        return None
    try:
        raw = _client(os.environ["REDIS_URL"]).get(_name(key))
        if raw and len(raw) <= 2_000_000:
            entry = json.loads(_cipher().decrypt(raw, ttl=ttl))
            if entry.get("key") == key and isinstance(entry.get("value"), dict):
                return entry["value"]
    except Exception:
        # Includes missing optional packages, timeouts and invalid ciphertext.
        record("errors")
    return None


def write(key, value, ttl):
    if not enabled():
        return
    try:
        raw = _cipher().encrypt(json.dumps({"key": key, "value": value}, ensure_ascii=False).encode())
        if len(raw) <= 2_000_000:
            _client(os.environ["REDIS_URL"]).set(_name(key), raw, ex=ttl)
    except Exception:
        record("errors")
