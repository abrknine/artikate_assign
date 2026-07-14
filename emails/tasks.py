import json

from celery import shared_task

from .rate_limiter import get_redis, try_acquire

DEAD_LETTER_KEY = "emails:dead_letter"
DELIVERED_KEY = "emails:delivered"
MAX_PROVIDER_ATTEMPTS = 3


class ProviderError(Exception):
    pass


def fake_provider_send(to, subject):
    if to.startswith("fail"):
        fails_wanted = int(to.split("-")[0][4:])
        calls = get_redis().incr(f"emails:provider_calls:{to}")
        if calls <= fails_wanted:
            raise ProviderError(f"simulated provider failure #{calls} for {to}")


# acks_late: job survives worker SIGKILL. max_retries=None must be set HERE —
# passing it to self.retry() means "use the default (3)", not unlimited.
@shared_task(bind=True, acks_late=True, max_retries=None)
def send_email(self, to, subject):
    if not try_acquire():
        raise self.retry(countdown=2)  # over the limit: requeue, don't sleep

    try:
        fake_provider_send(to, subject)
    except ProviderError as exc:
        fails = get_redis().incr(f"emails:failures:{self.request.id}")
        if fails >= MAX_PROVIDER_ATTEMPTS:  # retries exhausted -> park it, never drop it
            get_redis().rpush(DEAD_LETTER_KEY, json.dumps(
                {"task_id": self.request.id, "to": to, "subject": subject, "error": str(exc)}
            ))
            return f"dead-lettered after {fails} attempts"
        raise self.retry(exc=exc, countdown=2 ** fails)  # backoff: 2s, 4s, 8s

    get_redis().rpush(DELIVERED_KEY, self.request.id)
    return f"delivered to {to}"
