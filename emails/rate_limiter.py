import os
import uuid

import redis
from django.conf import settings

WINDOW_KEY = "emails:rate_window"
SEND_LOG_KEY = "emails:send_log"

# sliding window: drop entries older than 60s, count the rest, admit + record if under limit.
# runs as one atomic unit inside redis so concurrent workers can't race past the limit.
_LUA = """
local t = redis.call('TIME')
local now = tonumber(t[1]) + tonumber(t[2]) / 1000000

redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - tonumber(ARGV[2]))
local count = redis.call('ZCARD', KEYS[1])

if count < tonumber(ARGV[1]) then
    redis.call('ZADD', KEYS[1], now, ARGV[3])
    redis.call('RPUSH', KEYS[2], string.format('%.6f', now))
    return 1
end
return 0
"""

_client = None


def _limit():
    return int(os.environ.get("EMAIL_RATE_LIMIT", 200))


def _window():
    return float(os.environ.get("EMAIL_RATE_WINDOW", 60))


def get_redis():
    global _client
    if _client is None:
        _client = redis.Redis.from_url(settings.CELERY_BROKER_URL)
    return _client


def try_acquire():
    # True = send now (already counted), False = window full, retry later
    r = get_redis()
    allowed = r.eval(_LUA, 2, WINDOW_KEY, SEND_LOG_KEY, _limit(), _window(), uuid.uuid4().hex)
    return allowed == 1
