import base64

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.urls import reverse

from receiving.models import Invoice, InvoiceStatus
from receiving.tests.test_matching import sample_text, store_sample

pytestmark = pytest.mark.django_db

PASSWORD = 'test-only-password'


@pytest.fixture(autouse=True)
def reference_data():
    call_command('load_reference_data')


@pytest.fixture
def basic_auth(django_user_model):
    django_user_model.objects.create_user(username='staff', password=PASSWORD)
    credentials = base64.b64encode(f'staff:{PASSWORD}'.encode()).decode()
    return {'HTTP_AUTHORIZATION': f'Basic {credentials}'}


def upload(client, name, content, **headers):
    return client.post(reverse('api_invoice_list'), {'file': SimpleUploadedFile(name, content)}, **headers)


# DRF is not covered by LoginRequiredMiddleware: without IsAuthenticated the API would be open to anyone, and a program
# must get 401, not a redirect to the HTML login page.
def test_api_answers_401_to_a_request_without_a_login(client):
    invoice = store_sample('inv_08.json')

    responses = [
        client.get(reverse('api_invoice_list')),
        client.get(reverse('api_invoice_detail', args=[invoice.pk])),
        upload(client, 'inv_01.json', sample_text('inv_01.json').encode()),
    ]

    assert [response.status_code for response in responses] == [401, 401, 401]
    assert Invoice.objects.count() == 1


# An upload through the API must take the same path as the screen (parse, check, receive a clean invoice), and money
# must leave as exact text, never as a JSON float.
def test_invoice_uploaded_through_the_api_is_received_and_read_back_with_exact_amounts(client, basic_auth):
    created = upload(client, 'inv_01.json', sample_text('inv_01.json').encode(), **basic_auth)

    assert created.status_code == 201
    read = client.get(reverse('api_invoice_detail', args=[created.json()['id']]), **basic_auth).json()
    assert read['status'] == InvoiceStatus.RECEIVED
    assert read['total'] == str(Invoice.objects.get().total)


# The API must not let past the file rules of the upload form (kind, size, encoding).
def test_api_refuses_a_file_that_is_not_an_invoice(client, basic_auth):
    response = upload(client, 'inv.txt', b'{}', **basic_auth)

    assert response.status_code == 400
    assert not Invoice.objects.exists()
