import os
import subprocess
import sys
import time

from django.conf import settings
from django.test import SimpleTestCase

from . import rate_limiter
from .tasks import DEAD_LETTER_KEY, DELIVERED_KEY, send_email

TEST_LIMIT = 100     # shrunk from 200/60s so the test finishes in ~30s, same code path
TEST_WINDOW = 2.0
TEST_QUEUE = "emails-test"   # private queue so a stray dev worker can't steal test jobs


class RateLimitedQueueTest(SimpleTestCase):
    def test_500_jobs_no_loss_rate_respected_failures_retried(self):
        r = rate_limiter.get_redis()

        for pattern in ("emails:*", "celery", TEST_QUEUE, "unacked*", "_kombu*"):
            for key in r.scan_iter(pattern):
                r.delete(key)

        for i in range(497):
            send_email.apply_async((f"user{i}@example.com", "order confirmation"),
                                   queue=TEST_QUEUE)
        send_email.apply_async(("fail2-a@example.com", "flaky provider"), queue=TEST_QUEUE)
        send_email.apply_async(("fail2-b@example.com", "flaky provider"), queue=TEST_QUEUE)
        send_email.apply_async(("fail99-doomed@example.com", "permanently failing"),
                               queue=TEST_QUEUE)

        worker = subprocess.Popen(
            [sys.executable, "-m", "celery", "-A", "config", "worker",
             "-Q", TEST_QUEUE, "--pool=threads", "--concurrency=8", "--loglevel=warning"],
            cwd=settings.BASE_DIR,
            env={**os.environ,
                 "EMAIL_RATE_LIMIT": str(TEST_LIMIT),
                 "EMAIL_RATE_WINDOW": str(TEST_WINDOW)},
        )
        try:
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                done = r.llen(DELIVERED_KEY) + r.llen(DEAD_LETTER_KEY)
                if done >= 500:
                    break
                time.sleep(1)
        finally:
            worker.terminate()
            worker.wait(timeout=15)

        delivered = r.llen(DELIVERED_KEY)
        dead = r.llen(DEAD_LETTER_KEY)

        self.assertEqual(delivered + dead, 500,
                         f"jobs went missing: {delivered} delivered + {dead} dead != 500")
        self.assertEqual(dead, 1)

        # replay every send timestamp: no rolling window may ever hold more than the limit
        stamps = sorted(float(x) for x in r.lrange(rate_limiter.SEND_LOG_KEY, 0, -1))
        self.assertEqual(len(stamps), delivered + 2 + 2 + 3)
        j = 0
        for i in range(len(stamps)):
            while j < len(stamps) and stamps[j] < stamps[i] + TEST_WINDOW:
                j += 1
            self.assertLessEqual(j - i, TEST_LIMIT,
                                 f"{j - i} sends inside one {TEST_WINDOW}s window")

        self.assertEqual(int(r.get("emails:provider_calls:fail2-a@example.com")), 3)
        self.assertEqual(int(r.get("emails:provider_calls:fail99-doomed@example.com")), 3)
        self.assertIn(b"fail99-doomed@example.com", r.lrange(DEAD_LETTER_KEY, 0, -1)[0])
