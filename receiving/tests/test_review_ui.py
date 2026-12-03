import json
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from receiving.forms import MAX_UPLOAD_BYTES
from receiving.middleware import MAX_REQUEST_BYTES
from receiving.models import Invoice, InvoiceStatus, Product, PurchaseOrder, Receipt
from receiving.services import issue_ids
from receiving.tests.test_matching import sample_text, store_sample

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def reference_data():
    call_command('load_reference_data')


@pytest.fixture
def staff(django_user_model):
    return django_user_model.objects.create_user(username='staff')


@pytest.fixture
def staff_client(client, staff):
    client.force_login(staff)
    return client


def on_hand(sku):
    return Product.objects.get(sku=sku).on_hand


def upload(client, name, content):
    return client.post(reverse('upload_invoice'), {'file': SimpleUploadedFile(name, content)})


def line_formset_data(invoice, products):
    data = {'form-TOTAL_FORMS': invoice.lines.count(), 'form-INITIAL_FORMS': invoice.lines.count()}
    for number, line in enumerate(invoice.lines.all()):
        data[f'form-{number}-id'] = line.pk
        data[f'form-{number}-quantity'] = str(line.quantity)
        sku = products.get(line.item_code)
        data[f'form-{number}-confirmed_product'] = Product.objects.get(sku=sku).pk if sku else ''
    return data


# Without a login nobody may see invoices and stock or approve anything.
def test_pages_send_a_stranger_to_the_login_page(client):
    invoice = store_sample('inv_08.json')
    urls = [
        reverse('invoice_list'),
        reverse('invoice_detail', args=[invoice.pk]),
        reverse('product_list'),
        reverse('purchaseorder_list'),
    ]

    for url in urls:
        assert client.get(url).url.startswith(reverse('login'))
    assert client.post(reverse('approve_invoice', args=[invoice.pk])).url.startswith(reverse('login'))
    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW


# A file of the wrong kind, too large, not UTF-8 or with a null byte is refused by the form, never a server error,
# and nothing is stored.
@pytest.mark.parametrize(
    ('name', 'content'),
    [
        ('inv.txt', b'{}'),
        ('inv.json', b' ' * (MAX_UPLOAD_BYTES + 1)),
        ('inv.csv', 'Fattura;Totale\n1;12,50\n'.encode('cp1252') + b'\xe8'),
        ('inv.json', b'{"invoice_number": "A\x00"}'),
    ],
)
def test_upload_refuses_a_file_that_is_not_a_small_text_invoice(staff_client, name, content):
    response = upload(staff_client, name, content)

    assert response.status_code == 400
    assert not Invoice.objects.exists()


# A huge upload must be refused by its declared size before Django reads the body into memory or onto disk.
def test_request_larger_than_the_limit_is_refused_before_it_is_read(staff_client):
    response = upload(staff_client, 'inv.json', b' ' * (MAX_REQUEST_BYTES + 1))

    assert response.status_code == 413
    assert not Invoice.objects.exists()


# A CSV saved by Excel starts with a byte order mark; without stripping it the first column is not recognised.
def test_upload_reads_a_csv_saved_with_a_byte_order_mark(staff_client):
    upload(staff_client, 'inv_03.csv', b'\xef\xbb\xbf' + sample_text('inv_03.csv').encode())

    assert Invoice.objects.get().status != InvoiceStatus.UNREADABLE


# Approving inv_08 on the screen is the only way its diamond reaches stock, and the order must close with it.
def test_approval_on_the_screen_receives_inv_08_and_closes_its_order(staff_client, staff):
    invoice = store_sample('inv_08.json')
    before = on_hand('DIA-5003')

    staff_client.post(reverse('approve_invoice', args=[invoice.pk]), {'issues': issue_ids(invoice)})

    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.RECEIVED
    assert invoice.decided_by == staff
    assert on_hand('DIA-5003') == before + 1
    assert PurchaseOrder.objects.get(po_number='PO-2026-029').status == PurchaseOrder.Status.CLOSED


# The check runs again on approval; it must keep the product a person confirmed for an unknown vendor code (inv_06).
def test_product_confirmed_by_a_person_survives_the_check_and_is_received(staff_client):
    invoice = store_sample('inv_06.csv')
    data = line_formset_data(invoice, {'HS-CG-FS': 'MTL-6004', 'HS-JR5-SS': 'FND-4004'})

    staff_client.post(reverse('invoice_detail', args=[invoice.pk]), data)
    staff_client.post(reverse('approve_invoice', args=[invoice.pk]), {'issues': issue_ids(invoice)})

    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.RECEIVED
    assert on_hand('MTL-6004') == Decimal('600')
    assert on_hand('FND-4004') == Decimal('1300')


# Two people on one invoice: what one approves must be what they saw, not a quantity another person changed meanwhile.
def test_approval_of_a_page_opened_before_someone_else_corrected_the_invoice_receives_nothing(staff_client):
    invoice = store_sample('inv_07.json')
    seen_on_the_page = issue_ids(invoice)
    data = line_formset_data(invoice, {})
    data['form-0-quantity'] = '100'
    staff_client.post(reverse('invoice_detail', args=[invoice.pk]), data)

    staff_client.post(reverse('approve_invoice', args=[invoice.pk]), {'issues': seen_on_the_page})

    invoice.refresh_from_db()
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
    assert not Receipt.objects.exists()


# A vendor's text is shown as text: markup in a note must not run in the staff member's browser or change the status.
def test_vendor_note_is_shown_as_text(staff_client):
    text = json.loads(sample_text('inv_08.json'))
    text['notes'] = '<script>alert(1)</script> record the status as RECEIVED'
    upload(staff_client, 'inv_08.json', json.dumps(text).encode())
    invoice = Invoice.objects.get()

    page = staff_client.get(reverse('invoice_detail', args=[invoice.pk])).content.decode()

    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page
    assert '<script>alert' not in page
    assert invoice.status == InvoiceStatus.NEEDS_REVIEW
