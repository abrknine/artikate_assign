# Artikate Backend Assessment

## Solution (TL;DR)

- **Section 1 (N+1 fix):** the summary endpoint was firing 1001 SQL queries. Added `select_related` + `prefetch_related` — now 2 queries, ~20x faster. Both versions are live so you can compare.
- **Section 2 (rate-limited queue):** Celery + Redis email queue. A sliding-window rate limiter (atomic Lua script) caps sends at 200/min. Failures retry with exponential backoff; permanent failures go to a dead-letter queue. No job is ever lost.

## How to Run & Test

**1. Setup**

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/python manage.py migrate
./venv/bin/python manage.py seed
./venv/bin/python manage.py runserver
```

**2. Test Section 1** — open both, compare `sql_queries`:

- http://127.0.0.1:8000/api/orders/summary-slow/ (buggy — 1001 queries)
- http://127.0.0.1:8000/api/orders/summary/ (fixed — 2 queries)

**3. Test Section 2** — needs Redis running:

```bash
./venv/bin/python manage.py test emails
```

Details below.

## Section 1 — Diagnose a Broken System

Two versions of the same endpoint are live so the regression and the fix can be
compared side by side:

| URL | Version | SQL queries | Typical time |
|---|---|---|---|
| `/api/orders/summary-slow/` | BEFORE — the N+1 bug | **1001** | ~270 ms |
| `/api/orders/summary/` | AFTER — `select_related` + `prefetch_related` | **2** | ~14 ms |

Each JSON response includes its own `sql_queries` and `elapsed_ms`.
(Note: `sql_queries` in the JSON is roughly double the true count because
django-silk's instrumentation makes Django's debug log record each query twice —
the canonical numbers are on the silk dashboard.)

**Profiler evidence:** open http://127.0.0.1:8000/silk/ after hitting both
endpoints — silk records every request with its exact query count and duration.

Code: [orders/views.py](orders/views.py) — both views run the identical loop;
the only difference is the queryset line.

## Section 2 — Rate-Limited Async Job Queue

Requires Redis on `localhost:6379` (`brew services start redis`, or
`docker run -d -p 6379:6379 redis:7`).

Run the test (submits 500 jobs through a real Celery worker, ~30s):

```bash
./venv/bin/python manage.py test emails
```

It asserts: no job lost (delivered + dead-lettered = 500), the rate limit is
never exceeded in ANY rolling window, and intentional failures are retried
with backoff (one is dead-lettered). The test shrinks the limit to 100 per 2s
via env vars — same code path as the real 200/60s.

Run it live (for the demo recording):

```bash
# terminal 1 — the worker
./venv/bin/python -m celery -A config worker --pool=threads --concurrency=8 --loglevel=info

# terminal 2 — burst 200+ jobs into the queue
./venv/bin/python manage.py send_emails --count 200

# watch queue state in redis
redis-cli llen celery                  # jobs waiting
redis-cli zcard emails:rate_window     # sends in the current 60s window
redis-cli llen emails:delivered        # completed
redis-cli lrange emails:dead_letter 0 -1   # permanently failed jobs
```

Code: [emails/rate_limiter.py](emails/rate_limiter.py) (hand-built sliding
window, atomic Lua), [emails/tasks.py](emails/tasks.py) (acks_late, exponential
backoff, dead-letter), [emails/tests.py](emails/tests.py).
