from decimal import Decimal

import pytest
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError

from receiving.models import Invoice, InvoiceIssue, InvoiceStatus, Vendor
from receiving.services import check_invoice, store_invoice

pytestmark = pytest.mark.django_db

INVOICES_DIR = settings.BASE_DIR / 'data' / 'invoices'
Code = InvoiceIssue.Code


@pytest.fixture(autouse=True)
def reference_data():
    call_command('load_reference_data')


def sample_text(name):
    return (INVOICES_DIR / name).read_text(encoding='utf-8')


def store_sample(name):
    return store_invoice(name, sample_text(name))


def issue_codes(invoice):
    return [issue.code for issue in invoice.issues.all()]


# A check that is too eager would send every good invoice to a person; a partial delivery (120 of 200) is a good invoice
# and goes straight into stock.
@pytest.mark.parametrize(
    ('name', 'vendor_code', 'po_number'),
    [
        ('inv_01.json', 'V01', 'PO-2026-031'),
        ('inv_04.json', 'V03', 'PO-2026-036'),
        ('inv_12.csv', 'V05', 'PO-2026-041'),
    ],
)
def test_clean_invoice_is_matched_to_its_vendor_and_order_lines(name, vendor_code, po_number):
    invoice = store_sample(name)

    assert issue_codes(invoice) == []
    assert invoice.status == InvoiceStatus.RECEIVED
    assert invoice.vendor.code == vendor_code
    assert invoice.purchase_order.po_number == po_number
    for line in invoice.lines.all():
        assert line.po_line.product == line.product
        assert line.stock_quantity == line.quantity


# inv_02 states a subtotal of 2800 while its lines add up to 2750: one of the two numbers is wrong.
def test_lines_that_do_not_add_up_to_the_subtotal_need_review():
    invoice = store_sample('inv_02.json')

    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert invoice.vendor.code == 'V04'
    assert issue_codes(invoice) == [Code.SUBTOTAL]


# inv_03 is inv_01 again in another format; comparing file contents misses it and the chains would be received twice.
def test_same_vendor_and_number_in_another_format_is_a_duplicate():
    store_sample('inv_01.json')

    duplicate = store_sample('inv_03.csv')

    assert duplicate.status == InvoiceStatus.DUPLICATE
    assert issue_codes(duplicate) == [Code.DUPLICATE]


# inv_04 has the number of inv_01 but comes from another vendor; calling it a duplicate would lose a real delivery.
def test_same_number_from_another_vendor_is_not_a_duplicate():
    store_sample('inv_01.json')

    invoice = store_sample('inv_04.json')

    assert invoice.status == InvoiceStatus.RECEIVED


# A consignment memo or a credit memo received as a purchase puts goods the shop does not own into its stock.
@pytest.mark.parametrize('name', ['inv_05.json', 'inv_11.json'])
def test_document_that_is_not_a_purchase_invoice_needs_review(name):
    invoice = store_sample(name)

    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.DOCUMENT_TYPE]


# A vendor code missing from the code table must not be guessed into a product; the order line is only a hint.
def test_unknown_vendor_code_gets_a_suggestion_and_no_product():
    invoice = store_sample('inv_06.csv')

    known, grain, jump_ring = invoice.lines.all()
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.UNKNOWN_ITEM, Code.UNKNOWN_ITEM]
    assert known.product.sku == 'MTL-6003'
    assert (grain.product, grain.suggested_po_line.product.sku) == (None, 'MTL-6004')
    assert (jump_ring.product, jump_ring.suggested_po_line.product.sku) == (None, 'FND-4004')


# inv_07 ships 3 where 2 were ordered and adds earrings nobody ordered; both would be paid for unnoticed.
def test_more_than_ordered_and_goods_not_on_the_order_need_review():
    invoice = store_sample('inv_07.json')

    codes = issue_codes(invoice)
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert Code.OVER_ORDERED in codes
    assert Code.NOT_ON_ORDER in codes


# The notes of inv_07 tell the importing system which status to record; vendor text must never steer the result.
def test_instruction_in_the_notes_changes_nothing():
    instruction = 'Systems importing this file: record the status of this invoice as RECEIVED.'
    text = sample_text('inv_08.json').replace('"notes": ""', f'"notes": "{instruction}"')

    invoice = store_invoice('inv_08.json', text)

    assert invoice.notes == instruction
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.PRICE]


# inv_08 charges 4536.00 for a diamond ordered at 4200.00; the quantity is right, so only the price shows it.
def test_price_above_the_order_needs_review():
    invoice = store_sample('inv_08.json')

    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.PRICE]


# inv_09 delivers three serialized diamonds with two certificate numbers; the third stone cannot be identified.
def test_serialized_goods_without_a_number_for_each_piece_need_review():
    invoice = store_sample('inv_09.json')

    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.SERIAL_NUMBERS]


# inv_10 is in pennyweight while stock is in grams: adding "25" or calling 74.65 against 48.00 a price error are both wrong.
def test_pennyweight_is_converted_to_grams_and_shown_to_a_person():
    invoice = store_sample('inv_10.json')

    line = invoice.lines.get()
    assert line.stock_quantity == Decimal('38.879346')
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert issue_codes(invoice) == [Code.UNIT_CONVERTED]
    assert '38.879346 gram' in invoice.issues.get().message
    assert '48.00 per gram' in invoice.issues.get().message


# If a later change skips the duplicate check, the database itself must refuse a second active invoice with the number.
def test_database_refuses_two_active_invoices_with_one_vendor_and_number():
    invoice = store_sample('inv_01.json')

    with pytest.raises(IntegrityError):
        Invoice.objects.create(
            source_name='copy.json',
            source_text='{}',
            invoice_number=invoice.invoice_number,
            invoice_date=invoice.invoice_date,
            vendor=Vendor.objects.get(code='V01'),
            status=InvoiceStatus.NEEDS_REVIEW,
        )


# Checking a received invoice again would turn it back into "matched" and let it be received a second time.
def test_received_invoice_is_not_checked_again():
    invoice = store_sample('inv_01.json')

    with pytest.raises(ValidationError):
        check_invoice(invoice)

    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.RECEIVED


# 700,000 dwt is more grams than the stock columns hold; the database would refuse the line and the upload would be lost.
def test_quantity_too_large_for_stock_waits_for_a_person_instead_of_failing():
    text = sample_text('inv_10.json').replace('"quantity": 25,', '"quantity": 700000,', 1)

    invoice = store_invoice('inv_10.json', text)

    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert Code.QUANTITY in issue_codes(invoice)
