from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError

from receiving import services
from receiving.models import Invoice, InvoiceStatus, Product, PurchaseOrder, PurchaseOrderLine, Receipt
from receiving.outcomes import build_outcomes
from receiving.services import approve_invoice, issue_ids, receive_invoice, reject_invoice, store_invoice
from receiving.tests.test_matching import sample_text, store_sample

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def reference_data():
    call_command('load_reference_data')


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_user(username='staff')


def on_hand(sku):
    return Product.objects.get(sku=sku).on_hand


def order_status(po_number):
    return PurchaseOrder.objects.get(po_number=po_number).status


# The results file is what the shop would have in stock with nobody looking: a duplicate (inv_03) counted twice or
# a flagged invoice (inv_10) received on its own are the wrong numbers the owner forbids.
def test_only_clean_invoices_reach_stock_in_the_sample_run():
    outcomes = build_outcomes()

    received = [invoice['file'] for invoice in outcomes['invoices'] if invoice['received_lines']]
    assert received == ['inv_01.json', 'inv_04.json', 'inv_12.csv']
    assert [invoice['file'] for invoice in outcomes['invoices'] if invoice['status'] == 'received'] == received
    assert len(outcomes['invoices']) == 12
    assert len(outcomes['inventory']) == 40
    assert sum(len(lines) for lines in outcomes['purchase_orders'].values()) == 21
    assert outcomes['inventory']['CHN-2001'] == '6'
    assert outcomes['inventory']['FND-4003'] == '370'
    assert outcomes['inventory']['EAR-3001'] == '16'
    assert outcomes['inventory']['MTL-6001'] == '120'
    assert outcomes['purchase_orders']['PO-2026-036']['FND-4003'] == '120'
    assert outcomes['invoices'][3]['received_lines'][0] == {
        'sku': 'FND-4003',
        'quantity': '120',
        'unit': 'each',
        'po_number': 'PO-2026-036',
    }


# The command must give the same file on every run and must not eat what staff already did in the working database.
def test_sample_run_repeats_exactly_and_leaves_the_database_alone():
    Product.objects.filter(sku='CHN-2001').update(on_hand=Decimal('99'))

    first = build_outcomes()
    second = build_outcomes()

    assert first == second
    assert on_hand('CHN-2001') == Decimal('99')
    assert not Invoice.objects.exists()


# An order left open after everything arrived accepts a second delivery; one closed after 120 of 200 loses the other 80.
def test_full_delivery_closes_the_order_and_partial_delivery_keeps_it_open():
    store_sample('inv_01.json')
    store_sample('inv_04.json')

    assert order_status('PO-2026-031') == PurchaseOrder.Status.CLOSED
    assert order_status('PO-2026-036') == PurchaseOrder.Status.OPEN


# A person approving inv_08 is the only way its diamond gets into stock, and the record must say who decided.
def test_approval_by_a_person_receives_the_invoice_and_records_who_approved(staff):
    invoice = store_sample('inv_08.json')
    assert on_hand('DIA-5003') == Decimal('1')

    approve_invoice(invoice, staff, issue_ids(invoice))

    assert invoice.status == InvoiceStatus.RECEIVED
    assert invoice.decided_by == staff
    assert on_hand('DIA-5003') == Decimal('2')
    assert order_status('PO-2026-029') == PurchaseOrder.Status.CLOSED
    assert Receipt.objects.get().quantity == Decimal('1')


# A double click on "approve" or a repeated request must not add the goods to stock a second time.
def test_second_approval_adds_nothing(staff):
    invoice = store_sample('inv_08.json')
    approve_invoice(invoice, staff, issue_ids(invoice))

    with pytest.raises(ValidationError):
        approve_invoice(invoice, staff, issue_ids(invoice))

    assert on_hand('DIA-5003') == Decimal('2')
    assert Receipt.objects.count() == 1


# A failure halfway must not leave stock raised with no journal, or an order line counted for an invoice still open.
def test_failure_in_the_middle_of_receiving_leaves_nothing_behind(staff, monkeypatch):
    def fail(purchase_order_id):
        raise RuntimeError('the database went away')

    invoice = store_sample('inv_08.json')
    monkeypatch.setattr(services, 'close_purchase_order_if_complete', fail)

    with pytest.raises(RuntimeError):
        approve_invoice(invoice, staff, issue_ids(invoice))

    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert on_hand('DIA-5003') == Decimal('1')
    assert PurchaseOrderLine.objects.get(purchase_order__po_number='PO-2026-029').qty_received == Decimal('0')
    assert not Receipt.objects.exists()


# If a later change lets a received invoice through the status check, the database itself refuses the second receipt.
def test_database_refuses_a_second_receipt_for_one_invoice_line():
    line = store_sample('inv_01.json').lines.first()

    with pytest.raises(IntegrityError):
        Receipt.objects.create(invoice_line=line, product=line.product, quantity=line.stock_quantity)


# Approval must not push through what the system could not resolve: an unknown item (inv_06) has no product to add to,
# and consignment goods (inv_05) are not the shop's own stock.
@pytest.mark.parametrize(('name', 'sku'), [('inv_06.csv', 'MTL-6003'), ('inv_05.json', 'DIA-5002')])
def test_invoice_with_an_unresolved_line_or_a_memo_cannot_be_approved(staff, name, sku):
    invoice = store_sample(name)
    before = on_hand(sku)

    with pytest.raises(ValidationError):
        approve_invoice(invoice, staff, issue_ids(invoice))

    assert on_hand(sku) == before
    assert not Receipt.objects.exists()


# The issue says "2.5 chains cannot be received"; an approval that received them anyway would put half a piece in stock.
def test_part_of_a_piece_cannot_be_approved_into_stock(staff):
    text = sample_text('inv_01.json').replace('"quantity": 2,', '"quantity": 2.5,')
    invoice = store_invoice('inv_01.json', text)
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW

    with pytest.raises(ValidationError):
        approve_invoice(invoice, staff, issue_ids(invoice))

    assert on_hand('CHN-2001') == Decimal('4')


# A rejected invoice that could still be received would put refused goods into stock.
def test_rejected_invoice_is_never_received(staff):
    invoice = store_sample('inv_08.json')

    reject_invoice(invoice, staff)

    assert invoice.status == InvoiceStatus.REJECTED
    assert invoice.decided_by == staff
    with pytest.raises(ValidationError):
        receive_invoice(invoice, approved_by=staff)
    assert on_hand('DIA-5003') == Decimal('1')
