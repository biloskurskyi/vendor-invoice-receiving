import csv
import json
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from receiving.models import Product, PurchaseOrder, PurchaseOrderLine, Vendor, VendorItemCode

DATA_DIR = settings.BASE_DIR / 'data'


def read_csv(name):
    with open(DATA_DIR / name, newline='', encoding='utf-8') as file:
        return list(csv.DictReader(file))


class Command(BaseCommand):
    help = 'Load vendors, catalog, vendor item codes and purchase orders from data/. Existing rows are left as they are.'

    @transaction.atomic
    def handle(self, *args, **options):
        for row in read_csv('vendors.csv'):
            Vendor.objects.get_or_create(
                code=row['vendor_id'],
                defaults={
                    'name': row['name'],
                    'country': row['country'],
                    'currency': row['currency'],
                    'ships_on_memo': row['ships_on_memo'] == 'true',
                },
            )

        for row in read_csv('catalog.csv'):
            Product.objects.get_or_create(
                sku=row['sku'],
                defaults={
                    'name': row['name'],
                    'category': row['category'],
                    'unit': row['unit'],
                    'serialized': row['serialized'] == 'true',
                    'default_cost': Decimal(row['default_cost']),
                    'on_hand': Decimal(row['on_hand']),
                },
            )

        for row in read_csv('vendor_sku_map.csv'):
            VendorItemCode.objects.get_or_create(
                vendor=Vendor.objects.get(code=row['vendor_id']),
                vendor_item_code=row['vendor_item_code'],
                defaults={'product': Product.objects.get(sku=row['sku'])},
            )

        orders = json.loads((DATA_DIR / 'purchase_orders.json').read_text(encoding='utf-8'), parse_float=Decimal)
        for order in orders:
            purchase_order, _ = PurchaseOrder.objects.get_or_create(
                po_number=order['po_number'],
                defaults={
                    'vendor': Vendor.objects.get(code=order['vendor_id']),
                    'order_date': order['order_date'],
                    'currency': order['currency'],
                    'status': order['status'],
                },
            )
            for line in order['lines']:
                PurchaseOrderLine.objects.get_or_create(
                    purchase_order=purchase_order,
                    product=Product.objects.get(sku=line['sku']),
                    defaults={
                        'qty_ordered': Decimal(line['qty_ordered']),
                        'qty_received': Decimal(line['qty_received']),
                        'unit_cost': Decimal(line['unit_cost']),
                    },
                )

        self.stdout.write(
            f'Reference data: {Vendor.objects.count()} vendors, {Product.objects.count()} products, '
            f'{VendorItemCode.objects.count()} vendor item codes, {PurchaseOrder.objects.count()} purchase orders, '
            f'{PurchaseOrderLine.objects.count()} purchase order lines.'
        )
