from django.core.exceptions import ValidationError
from django.db import transaction

from receiving.models import Invoice, InvoiceCharge, InvoiceLine
from receiving.parsing import parse_invoice


def store_invoice(file_name, text):
    try:
        invoice, lines, charges = parse_invoice(file_name, text)
    except ValidationError as error:
        return Invoice.objects.create(source_name=file_name, source_text=text, parse_error=' '.join(error.messages))

    with transaction.atomic():
        invoice.save()
        InvoiceLine.objects.bulk_create(lines)
        InvoiceCharge.objects.bulk_create(charges)
    return invoice
