from django.core.management.base import BaseCommand
from apps.access_management.default_permissions import seed_default_permissions


class Command(BaseCommand):
    help = "Seed or synchronize default SystemPermission records into the database"

    def handle(self, *args, **options):
        created, updated = seed_default_permissions()
        self.stdout.write(
            self.style.SUCCESS(
                f"Successfully synced system permissions. Created: {created}, Updated: {updated}"
            )
        )
