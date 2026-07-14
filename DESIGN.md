DESIGN - Section 2, Rate-Limited Async Job Queue

The problem

The provider allows 200 emails per minute but we receive 2000 requests in under 10 seconds. Thats 10 minutes of sending arriving in 10 seconds, so the only sane design is accept fast, send slow. The API just pushes a job into a queue and returns, and separate worker processes drain the queue at the allowed pace.

Why Celery + Redis over the other two

Celery + Redis (what I chose) - celery is the standard task queue in python, it already solves the hard parts of this spec: acks_late gives me crash safety (a job is only removed from the broker after the task finishes), retry with countdown is built in, and redis is already in my stack as the broker. Trade-off im accepting: celery is a heavy machine with a lot of config surface and debugging it is not fun, and redis keeps the queue in RAM first, so if redis itself dies hard you can lose the last few seconds of jobs unless AOF persistence is on.

Django Q - simpler and django native, and its default broker stores jobs as rows in your own database, which is actually the strongest durability of the three. But workers poll the db, retry and ack controls are coarse, and a 2000 job burst plus constant polling hammers the same database that serves app traffic. Good for nightly reports, wrong for flash sales.

Custom queue on raw redis - I have built custom queues before, but meeting this spec means hand building safe hand-off (so a crashed workers job isnt lost), dead worker detection and requeue, retry counters with backoff and a dead letter store. Every one of those is already solved inside celery and every one is easy to get subtly wrong. Good learning exercise, wrong choice for production email.

Rate limiter - why sliding window (option B)

Fixed window (INCR + EXPIRE) is the simplest but has the boundary burst problem: 200 emails at 12:00:59 and 200 more at 12:01:01 is 400 emails in 2 seconds, and the provider measures rolling windows so that gets you banned. Token bucket is built to allow controlled bursts, which is exactly what I dont want here, and a correct distributed refill needs more moving parts for no benefit. Sliding window (sorted set + ZREMRANGEBYSCORE) is the only one whose guarantee is literally the requirement: no rolling 60 second slice ever contains more than 200 sends. It costs a bit more memory (one zset entry per send) which is nothing at 200/min.

How atomicity is guaranteed

The whole check is one lua script (emails/rate_limiter.py): remove entries older than 60s, ZCARD to count, and if under the limit ZADD this send - all in one script. Redis is single threaded and runs a script start to finish, so two workers who both see 199 is impossible, the second script waits and counts 200. I used lua and not MULTI/EXEC because MULTI cant make a decision based on a value it read mid transaction, lua can. The script also uses redis TIME so all workers share one clock.

Redis failure - fail open or closed

Closed. If redis is down the limiter cant answer, so we dont send and the job retries later. A delayed email is fine, blowing the provider limit blind risks the whole sending account. In this design it barely matters anyway: redis is also the broker, so if redis is down no jobs are being delivered to workers in the first place.

Denied jobs - no time.sleep

sleep only paces one process, the limit is global across all workers, so a denied task does self.retry(countdown=2) - the job goes back to the broker with a small delay and the worker immediately picks other work. The queue is the waiting room, not the worker.
