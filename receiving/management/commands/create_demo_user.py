from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

DEMO_USERNAME = 'staff'


class Command(BaseCommand):
    help = 'Create the demo login "staff" with the password from DEMO_USER_PASSWORD, if it does not exist yet.'

    def handle(self, *args, **options):
        User = get_user_model()
        if not settings.DEMO_USER_PASSWORD or User.objects.filter(username=DEMO_USERNAME).exists():
            return
        User.objects.create_user(username=DEMO_USERNAME, password=settings.DEMO_USER_PASSWORD)
        self.stdout.write(f'Created the demo login "{DEMO_USERNAME}".')
