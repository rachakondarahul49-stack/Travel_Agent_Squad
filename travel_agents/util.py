"""Small helpers shared by agents."""
from __future__ import annotations

import hashlib
import json
import logging
import random
import urllib.request

log = logging.getLogger(__name__)


def seeded_rng(*parts) -> random.Random:
    """Same inputs -> same 'random' numbers, so search results are stable and testable."""
    digest = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(digest[:16], 16))


def http_get_json(url: str, timeout: float = 8.0):
    """GET a JSON URL with a timeout. Returns None on any failure."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "travel-agent-squad/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception as exc:
        log.warning("GET %s failed: %s", url.split("?")[0], exc)
        return None
