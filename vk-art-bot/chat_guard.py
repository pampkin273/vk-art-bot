"""Address chat commands precisely and limit repeated command requests."""

import re
import time
from collections import OrderedDict, deque


ADDRESS = re.compile(
    r"^(?:\[club(?P<tag>[0-9]+)\|[^\]\r\n]*\]|"
    r"@?club(?P<plain>[0-9]+)(?=$|[\s,:]))[\s,:]*",
    re.IGNORECASE,
)


def addressed_text(text, group_id):
    text = (text or "").strip()
    match = ADDRESS.match(text)
    if not match:
        return text
    target = int(match.group("tag") or match.group("plain"))
    if target != group_id:
        return None
    return text[match.end():].strip()


def command_token(text):
    text = (text or "").lstrip("📋 \t\r\n").lower().replace("ё", "е")
    token = text.split(maxsplit=1)[0] if text else ""
    return token.rstrip(":") if token in {"#закреп:", "закреп:"} else token


class CommandLimiter:
    def __init__(self, limit=6, period=10.0, max_keys=4096, clock=time.monotonic):
        if limit < 1 or period <= 0 or max_keys < 1:
            raise ValueError("Positive command limits are required")
        self.limit = limit
        self.period = period
        self.max_keys = max_keys
        self.clock = clock
        self.buckets = OrderedDict()

    def check(self, peer_id, user_id):
        """Return (allowed, notify); game/community messages are exempt."""
        if user_id <= 0:
            return True, False
        now = self.clock()
        cutoff = now - self.period
        while self.buckets and next(iter(self.buckets.values()))[2] <= cutoff:
            self.buckets.popitem(last=False)
        key = (peer_id, user_id)
        state = self.buckets.pop(key, [deque(), float("-inf"), now])
        requests = state[0]
        while requests and requests[0] <= cutoff:
            requests.popleft()
        allowed = len(requests) < self.limit
        notify = not allowed and now >= state[1]
        if allowed:
            requests.append(now)
        elif notify:
            state[1] = now + self.period
        state[2] = now
        self.buckets[key] = state
        while len(self.buckets) > self.max_keys:
            self.buckets.popitem(last=False)
        return allowed, notify
