from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from receiving.matching import PURCHASE_DOCUMENT_TYPES, match_invoice
from receiving.models import (
    FINAL_INVOICE_STATUSES,
    Invoice,
    InvoiceCharge,
    InvoiceIssue,
    InvoiceLine,
    InvoiceStatus,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Receipt,
)
from receiving.parsing import parse_invoice

OPEN_INVOICE_STATUSES = [InvoiceStatus.NEEDS_REVIEW, InvoiceStatus.MATCHED]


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
        if invoice.status == InvoiceStatus.MATCHED:
            receive_invoice(invoice)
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


@transaction.atomic
def correct_invoice(invoice, line_formset):
    lock_open_invoice(invoice)
    line_formset.save()
    check_invoice(invoice)


@transaction.atomic
def approve_invoice(invoice, user, seen_issue_ids):
    lock_open_invoice(invoice)
    # Every check makes new issue rows: other ids mean someone corrected the invoice after the page was opened.
    if issue_ids(invoice) != seen_issue_ids:
        raise ValidationError('The invoice changed since the page was opened. Look at it again.')
    seen = issue_messages(invoice)
    check_invoice(invoice)
    # The person approved the issues they saw; if the picture changed meanwhile, the invoice waits with the new one.
    if issue_messages(invoice) == seen:
        receive_invoice(invoice, approved_by=user)


@transaction.atomic
def reject_invoice(invoice, user):
    lock_open_invoice(invoice)
    invoice.status = InvoiceStatus.REJECTED
    invoice.decided_by = user
    invoice.decided_at = timezone.now()
    invoice.save(update_fields=['status', 'decided_by', 'decided_at'])


@transaction.atomic
def receive_invoice(invoice, approved_by=None):
    lock_open_invoice(invoice)
    if approved_by is None and invoice.status != InvoiceStatus.MATCHED:
        raise ValidationError('An invoice with open issues is received only after a person approves it.')
    if invoice.document_type not in PURCHASE_DOCUMENT_TYPES:
        raise ValidationError(f'{invoice.document_type} is not a purchase invoice and is not received into stock.')
    if invoice.issues.filter(code=InvoiceIssue.Code.QUANTITY).exists():
        raise ValidationError('A quantity that cannot be in stock (zero, negative or part of a piece) is not received.')
    lines = list(invoice.lines.all())
    for line in lines:
        if line.product_id is None or line.stock_quantity is None:
            raise ValidationError(f'Line {line.line_no} has no product or no quantity to receive.')

    # no_key: the invoice lines saved above already hold a key-share lock on these products through their foreign key;
    # a full FOR UPDATE taken after it by two invoices at once would deadlock.
    list(
        Product.objects.select_for_update(no_key=True)
        .filter(pk__in=[line.product_id for line in lines])
        .order_by('pk')
    )
    Receipt.objects.bulk_create(
        Receipt(invoice_line=line, product_id=line.product_id, po_line_id=line.po_line_id, quantity=line.stock_quantity)
        for line in lines
    )
    for line in lines:
        Product.objects.filter(pk=line.product_id).update(on_hand=F('on_hand') + line.stock_quantity)
        if line.po_line_id is not None:
            PurchaseOrderLine.objects.filter(pk=line.po_line_id).update(
                qty_received=F('qty_received') + line.stock_quantity
            )
    if invoice.purchase_order_id is not None:
        close_purchase_order_if_complete(invoice.purchase_order_id)

    invoice.status = InvoiceStatus.RECEIVED
    invoice.decided_by = approved_by
    invoice.decided_at = timezone.now()
    invoice.save(update_fields=['status', 'decided_by', 'decided_at'])


def lock_open_invoice(invoice):
    invoice.refresh_from_db(from_queryset=Invoice.objects.select_for_update())
    if invoice.status not in OPEN_INVOICE_STATUSES:
        raise ValidationError(f'An invoice that is {invoice.get_status_display().lower()} cannot be decided again.')


def issue_ids(invoice):
    return ','.join(str(pk) for pk in invoice.issues.values_list('pk', flat=True))


def issue_messages(invoice):
    return list(invoice.issues.values_list('message', flat=True))


def close_purchase_order_if_complete(purchase_order_id):
    purchase_order = PurchaseOrder.objects.select_for_update().get(pk=purchase_order_id)
    if not purchase_order.lines.filter(qty_received__lt=F('qty_ordered')).exists():
        purchase_order.status = PurchaseOrder.Status.CLOSED
        purchase_order.save(update_fields=['status'])
