# orders/management/commands/seed.py — custom CLI command: `python manage.py seed`
# (Django convention: any file in management/commands/ becomes a manage.py subcommand.)
# Seeds 5 customers and 500 orders (2 items each) so the N+1 cost is clearly visible.
from django.core.management.base import BaseCommand

from orders.models import Customer, Order, OrderItem


class Command(BaseCommand):
    def handle(self, *args, **options):
        # wipe so the command is re-runnable (cascades delete orders + items)
        Customer.objects.all().delete()

        customers = [Customer.objects.create(name=f"Customer {i}") for i in range(5)]

        for n in range(500):
            order = Order.objects.create(customer=customers[n % 5], amount=n + 0.99)
            OrderItem.objects.create(order=order, product_name=f"Product A{n}")
            OrderItem.objects.create(order=order, product_name=f"Product B{n}")

        self.stdout.write("Seeded: 5 customers, 500 orders, 1000 items")
