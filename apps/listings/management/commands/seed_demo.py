from django.core.management.base import BaseCommand

from apps.listings.demo_data import DEMO_PASSWORD, DEMO_USERS, seed_demo_data


class Command(BaseCommand):
    help = "Populate realistic German rental demo data idempotently."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete existing demo records and recreate them from scratch.",
        )

    def handle(self, *args, **options):
        created = seed_demo_data(reset=options["reset"])
        self.stdout.write(
            self.style.SUCCESS(
                "Demo seed complete: "
                + ", ".join(f"{key}={val}" for key, val in created.items())
                + "."
            )
        )
        self.stdout.write(f"Demo password: {DEMO_PASSWORD}")
        for user in DEMO_USERS:
            role = "landlord+renter" if user["landlord"] else "renter"
            self.stdout.write(f" - {user['email']} ({role})")
