
my thought process

                           Section 1

Since the view is not changed and users are facing the issue, that means in the new ship the problem is something else that the view depends on. My first thought was indexing, but if someone removed the index then it would be a problem for all users, not just users with 200+ orders. As orders increase we are facing issues, that means it has something to do with queries - we are querying again and again as we need more data.

Code was working the same before, so my take is the view already had an N+1 loop in it, it just didn't show because all the data was being served from redis. This deployment might have deleted the caches, so the problem comes down to N+1 queries. The cache is only the reason it showed up now, not the root cause - if it was only cache, the cache would refill and it would go back to normal. It stayed slow, so the real root cause is the N+1 under it.

Evaluating the other options - serialization overhead: 80ms to 30sec is surely not the time CPU takes to convert objects into json, its too much, so it is surely a db and orm level issue.

Root cause

N+1 queries. It might be a loop in the code, or in the new deployment someone removed select_related("customer") from a shared queryset(sinse it shared so other developer deleted it as it was not needed for him).
 Nothing crashes when that happens, django just falls back to lazy loading - every order.customer access silently fires one extra query. 500 orders = 1 + 500 + 500 = 1001 queries. This is the only option where time grows with a single users order count while other users stay fast.

VeryImp: in production this queryset would have come from a shared helper, in the demo i wrote it directly in the view to keep the repro minimal - the query pattern hitting the db is the same either way

                          Section 2

All the architecture and rate limiter reasoning is in DESIGN.md. Code: emails/rate_limiter.py, emails/tasks.py, emails/tests.py.

What happens to in-flight tasks if the worker is SIGKILL'd

So by default celery deletes the job from redis as soon as a worker picks it up. Which means if the worker gets killed in the middle, that job is just gone, nobody will ever know. Thats bad. So i turned on CELERY_TASK_ACKS_LATE = True, now the delete only happens after my task function finishes. If worker dies in between, no delete happened, redis still has the job and gives it to another worker. I also added CELERY_TASK_REJECT_ON_WORKER_LOST = True and kept CELERY_WORKER_PREFETCH_MULTIPLIER = 1 so one worker doesnt grab a bunch of extra jobs that die along with it.

The catch with this - the email can go twice. If the worker dies right after sending but before telling redis its done, the retry sends it again. Im ok with that, getting the same confirmation mail twice is annoying but a lost OTP means the user is stuck. If i really had to avoid duplicates i would keep a "already sent" flag in redis and check it before sending.


                  section 3(only solution didnt write code due to time)

The core idea - you cannot trust every developer to remember .filter(tenant=...) on every query, so the filter has to live inside the gate that every query passes through, which is the model manager. A custom TenantManager overrides get_queryset() and returns super().get_queryset().filter(tenant=get_current_tenant()). Since objects is that gate, Order.objects.all() or any .filter() chain on top of it is already scoped, there is nothing for a developer to forget.

Who is the "current tenant" - a middleware runs at the start of every request, reads the tenant from the subdomain (nike.myapp.com) or from a JWT claim, and stores it in a contextvars.ContextVar. The manager reads that same variable whenever any query runs. The middleware resets it after the response so nothing leaks into the next request. If no tenant is set the manager should return nothing / raise instead of returning everything - fail closed, same principle as my rate limiter in section 2.

Tests i would write - prove the negative, not the positive. Set tenant A, create an order, switch context to tenant B, assert Order.objects.all() does not contain As order and Order.objects.get(id=that_order) raises DoesNotExist. Plus a test that plain .objects.all() with no filter is still scoped, because thats exactly the call that leaks data when someone forgets.

The async question - thread locals assume one thread handles one request at a time. In sync django (wsgi) thats true, so threading.local() works. In async django one thread runs many requests interleaved, like the node event loop. Request A (nike) sets the thread local, hits an await, request B (adidas) resumes on the same thread and overwrites the same variable, then A comes back and reads adidas as its tenant - a cross tenant leak, the exact thing this design exists to prevent. The fix is contextvars, pythons version of nodes AsyncLocalStorage. A ContextVar is scoped to the async task, not the thread, so each requests context carries its own copy across awaits and they cant see each other. contextvars also works fine in normal sync code, so the safe move is to use contextvars everywhere and never threading.local for request scoped data.


                          Section 4 (answering A and B)

Question A - Django admin performance with 500k+ rows

First thing i would check is the COUNT queries. The admin list page runs SELECT COUNT(*) on the whole table for pagination, twice actually (full count plus filtered count), and on 500k rows thats a full table scan. Fix: set show_full_result_count = False on the ModelAdmin so it stops counting the full table, and if its still heavy swap in a custom Paginator that returns a cached or estimated count.

Second, N+1 again. If any column shown in the admin list comes from a related table (like customer name on an order row), django quietly runs one extra query per row - same disease as my section 1. Fix: list_select_related = ("customer",) on the ModelAdmin, one join instead of one query per row.

Third, foreign key widgets. If the edit form or the sidebar filter renders a dropdown of a related table that also has huge row counts, django loads every option into the select. Fix: raw_id_fields = ("customer",) so admin shows a plain id box, or autocomplete_fields which loads options through a search endpoint instead of all at once.

Trade-offs im accepting: no exact result count shown, and admins lose the friendly dropdown. Both are nothing compared to a page that doesnt load.

Question B - Pagination trade-offs
            have worked with both in production app
Offset pagination (LIMIT 20 OFFSET 9000) - the database cannot jump to row 9000, it walks through and throws away all 9000 rows before it, on every page request. So page 1 is fast and page 450 is slow, it degrades the deeper you go. The worse problem is data moving under you: on a mobile infinite scroll, if a new record lands at the top between page 1 and page 2, everything shifts by one and the user sees the last item of page 1 again on page 2 (duplicate), and if a record got deleted an item silently gets skipped. Users notice the duplicate, they never notice the missing one, which is scarier. Plus side - trivial to implement and users can jump straight to page N.

Cursor pagination - the client sends back a cursor, basically "the last id/timestamp i saw", and the query is WHERE created_at < cursor ORDER BY created_at DESC LIMIT 20. With an index on the cursor column thats an index seek, page 9000 costs the same as page 1. Inserts and deletes dont shift anything because the cursor is anchored to a row, not a position - no duplicates, no skips. The costs: no jumping to an arbitrary page, and you need a stable indexed ordering key (created_at plus id as tiebreaker).

For a mobile infinite scroll over 10k mutable records i pick cursor. Offset i would only keep for small internal admin tables where "go to page 7" matters more than scale.
