from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from sales.models import Employee, Role, Sale, SaleLine, Store

EMPLOYEES = {'maya': 'associate', 'dev': 'manager', 'rosa': 'manager', 'elena': 'owner'}

SALES = {
    1001: [
        {
            'sku': 'RNG-1001',
            'description': '14k gold band 4mm',
            'unit_price': Decimal('899.00'),
            'unit_cost': Decimal('410.00'),
            'quantity': Decimal('1'),
        },
        {
            'sku': 'CHN-2003',
            'description': 'Sterling rope chain 20in',
            'unit_price': Decimal('129.99'),
            'unit_cost': Decimal('38.50'),
            'quantity': Decimal('2'),
        },
    ],
    1002: [
        {
            'sku': 'NCK-5001',
            'description': 'Diamond necklace 18in',
            'unit_price': Decimal('50000.00'),
            'unit_cost': Decimal('30000.00'),
            'quantity': Decimal('1'),
        },
    ],
}


class Command(BaseCommand):
    help = 'Load one example store, its four employees and sales 1001 and 1002. Existing rows are left as they are.'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEMO_USER_PASSWORD:
            self.stdout.write('Sales example: skipped, DEMO_USER_PASSWORD is empty.')
            return

        store, _ = Store.objects.get_or_create(
            name='Example store',
            defaults={'max_discount_amount': Decimal('1000.00'), 'max_discount_quantity': Decimal('10')},
        )

        User = get_user_model()
        for username, role_name in EMPLOYEES.items():
            user = User.objects.filter(username=username).first()
            if user is None:
                user = User.objects.create_user(username=username, password=settings.DEMO_USER_PASSWORD)
            Employee.objects.get_or_create(
                user=user, defaults={'role': Role.objects.get(name=role_name), 'store': store}
            )

        for sale_id, lines in SALES.items():
            sale, created = Sale.objects.get_or_create(
                pk=sale_id, defaults={'store': store, 'created_by': User.objects.get(username='maya')}
            )
            if created:
                SaleLine.objects.bulk_create(SaleLine(sale=sale, **line) for line in lines)

        self.stdout.write(
            f'Sales example: {Store.objects.count()} store, {Employee.objects.count()} employees, '
            f'{Sale.objects.count()} sales, {SaleLine.objects.count()} sale lines.'
        )
