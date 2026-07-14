# Artikate Backend Assessment

📹 [Video walkthrough](https://drive.google.com/file/d/1av3lL4gDG5iITlfcYa63ZMxuyFljLRQx/view?usp=sharing)

Two parts: an N+1 query fix and a rate-limited async email queue.

## Section 1 — N+1 Fix

The order summary endpoint fired **1001 SQL queries**. Fixed with `select_related` + `prefetch_related` — now **2 queries**, ~20x faster. Both versions are live to compare. Code: [orders/views.py](orders/views.py).

## Section 2 — Rate-Limited Queue

Celery + Redis email queue. A sliding-window rate limiter (atomic Lua script) caps sends at **200/min**. Failures retry with exponential backoff; permanent failures go to a dead-letter queue. No job is ever lost. Code: [emails/rate_limiter.py](emails/rate_limiter.py), [emails/tasks.py](emails/tasks.py).

## Run

```bash
python3 -m venv venv
./venv/bin/pip install -r requirements.txt
./venv/bin/python manage.py migrate
./venv/bin/python manage.py seed
./venv/bin/python manage.py runserver
```

## Test Section 1

Open both, compare `sql_queries` in the response:

- http://127.0.0.1:8000/api/orders/summary-slow/ — buggy, 1001 queries
- http://127.0.0.1:8000/api/orders/summary/ — fixed, 2 queries

Profiler: http://127.0.0.1:8000/silk/

## Test Section 2

Start Redis (`brew services start redis` or `docker run -d -p 6379:6379 redis:7`), then:

```bash
./venv/bin/python manage.py test emails
```

Pushes 500 jobs through a real Celery worker (~30s) and asserts: nothing lost, rate limit never exceeded, failures retried then dead-lettered.
