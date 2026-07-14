from django.core.management.base import BaseCommand

from emails.tasks import send_email


class Command(BaseCommand):
    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=100)

    def handle(self, *args, **options):
        n = options["count"]
        for i in range(n):
            send_email.delay(f"user{i}@example.com", "order confirmation")
        send_email.delay("fail2-demo@example.com", "will fail twice, then succeed")
        send_email.delay("fail99-demo@example.com", "will be dead-lettered")
        self.stdout.write(f"Enqueued {n + 2} jobs (incl. 1 flaky, 1 doomed)")
