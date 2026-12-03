from django.core.exceptions import ValidationError
from django.db import transaction

from receiving.matching import match_invoice
from receiving.models import FINAL_INVOICE_STATUSES, Invoice, InvoiceCharge, InvoiceIssue, InvoiceLine, InvoiceStatus
from receiving.parsing import parse_invoice


def store_invoice(file_name, text):
    try:
        invoice, lines, charges = parse_invoice(file_name, text)
    except ValidationError as error:
        return Invoice.objects.create(
            source_name=file_name,
            source_text=text,
            parse_error=' '.join(error.messages),
            status=InvoiceStatus.UNREADABLE,
        )

    with transaction.atomic():
        invoice.save()
        InvoiceLine.objects.bulk_create(lines)
        InvoiceCharge.objects.bulk_create(charges)
        check_invoice(invoice)
    return invoice


@transaction.atomic
def check_invoice(invoice):
    invoice.refresh_from_db(from_queryset=Invoice.objects.select_for_update())
    if invoice.status in FINAL_INVOICE_STATUSES:
        raise ValidationError(f'An invoice that is {invoice.get_status_display().lower()} is not checked again.')

    lines = list(invoice.lines.all())
    invoice.issues.all().delete()
    invoice.status, issues = match_invoice(invoice, lines)
    invoice.save(update_fields=['status', 'vendor', 'purchase_order'])
    InvoiceLine.objects.bulk_update(lines, ['product', 'po_line', 'suggested_po_line', 'stock_quantity'])
    InvoiceIssue.objects.bulk_create(issues)
