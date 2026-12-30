from decimal import Decimal

from django.db import migrations

ROLES = {'associate': Decimal('5'), 'manager': Decimal('20'), 'owner': None}


def add_roles(apps, schema_editor):
    Role = apps.get_model('sales', 'Role')
    for name, max_percent in ROLES.items():
        Role.objects.get_or_create(name=name, defaults={'max_percent': max_percent})


class Migration(migrations.Migration):

    dependencies = [
        ('sales', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(add_roles, migrations.RunPython.noop),
    ]
