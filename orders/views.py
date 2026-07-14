# orders/views.py — SECTION 1: the broken endpoint and its fix.
#
# Both views build the EXACT same JSON. The only difference is one line:
# the queryset. That single line is the entire root cause and the entire fix.
#
# Each response also reports how many SQL queries it ran and how long it took
# (possible because DEBUG=True makes Django log queries on `connection.queries`),
# so the before/after is visible right in the browser — plus in silk at /silk/.
#
# NOTE: silk's instrumentation wraps every query, so `connection.queries` counts
# each one TWICE (slow ≈ 2003, fast ≈ 5). The true counts are on the silk
# dashboard: slow = 1001 (1 + 500 + 500), fast = 2. Same story either way.
import time

from django.db import connection
from django.http import JsonResponse

from .models import Order


def summary_slow(request):
    """BEFORE — the N+1 bug.

    Order.objects.all() fetches ONLY the orders table (1 query).
    Relations are lazy in Django: the first time we touch `order.customer`
    or `order.items` on each order, the ORM silently fires ANOTHER query.
    With 500 orders that's 1 + 500 (customer) + 500 (items) = 1001 queries.
    """
    start = time.monotonic()

    orders = Order.objects.all()  # <-- 1 query, relations NOT loaded

    data = []
    for order in orders:
        data.append({
            "id": order.id,
            "customer": order.customer.name,                    # lazy: +1 query PER order
            "items": [i.product_name for i in order.items.all()],  # lazy: +1 query PER order
            "amount": str(order.amount),
        })

    return JsonResponse({
        "orders": len(data),
        "sql_queries": len(connection.queries),          # proof of the N+1
        "elapsed_ms": round((time.monotonic() - start) * 1000, 1),
        "data": data,
    })


def summary_fast(request):
    """AFTER — the fix. Same loop, same output, 3 queries total.

    select_related("customer"): SQL JOIN onto customers — customer comes back
      in the SAME row as the order, so `order.customer` is a plain attribute read.
    prefetch_related("items"): 2nd query `...WHERE order_id IN (all ids)`,
      then Django stitches items onto their orders in memory — so
      `order.items.all()` reads from that cache instead of hitting the DB.
    """
    start = time.monotonic()

    orders = Order.objects.select_related("customer").prefetch_related("items")  # <-- THE FIX

    data = []
    for order in orders:
        data.append({
            "id": order.id,
            "customer": order.customer.name,                    # no query: JOINed already
            "items": [i.product_name for i in order.items.all()],  # no query: prefetched
            "amount": str(order.amount),
        })

    return JsonResponse({
        "orders": len(data),
        "sql_queries": len(connection.queries),          # should be ~3
        "elapsed_ms": round((time.monotonic() - start) * 1000, 1),
        "data": data,
    })
