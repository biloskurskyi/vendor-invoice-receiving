from decimal import Decimal

import pytest
from django.core.management import call_command
from django.db import IntegrityError

from receiving.models import Product, PurchaseOrder, PurchaseOrderLine, Vendor, VendorItemCode

pytestmark = pytest.mark.django_db


# A loader that silently skips or doubles a row leaves invoices with nothing to match against.
def test_load_brings_every_row_of_every_file():
    call_command('load_reference_data')

    assert Vendor.objects.count() == 7
    assert Product.objects.count() == 40
    assert VendorItemCode.objects.count() == 36
    assert PurchaseOrder.objects.count() == 10
    assert PurchaseOrderLine.objects.count() == 21


# A number that passed through float or lost digits makes a PO price differ from the invoice by a cent.
def test_money_and_quantities_keep_every_digit():
    call_command('load_reference_data')

    assert Product.objects.get(sku='FND-4004').default_cost == Decimal('0.18')
    line = PurchaseOrderLine.objects.get(purchase_order__po_number='PO-2026-036', product__sku='FND-4003')
    assert line.qty_ordered == Decimal('200')
    assert line.unit_cost == Decimal('1.85')


# The loader runs on every start of the app; it must not reset stock that was already received.
def test_reload_keeps_received_stock():
    call_command('load_reference_data')
    Product.objects.filter(sku='CHN-2001').update(on_hand=Decimal('6'))

    call_command('load_reference_data')

    assert Product.objects.get(sku='CHN-2001').on_hand == Decimal('6')
    assert Product.objects.count() == 40


# A bug in later code must not be able to drive stock below zero unnoticed: the database itself refuses.
def test_database_refuses_negative_stock():
    call_command('load_reference_data')

    with pytest.raises(IntegrityError):
        Product.objects.filter(sku='CHN-2001').update(on_hand=Decimal('-1'))
