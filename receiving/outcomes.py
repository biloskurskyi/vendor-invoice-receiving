from django.conf import settings
from django.core.management import call_command
from django.db import transaction

from receiving.matching import plain
from receiving.models import (
    Invoice,
    InvoiceStatus,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Receipt,
    Vendor,
    VendorItemCode,
)
from receiving.services import store_invoice

INVOICES_DIR = settings.BASE_DIR / 'data' / 'invoices'
INVOICE_SUFFIXES = {'.json', '.csv'}
RECEIVED_NOTE = 'No discrepancies found; received automatically.'
# Children before the rows they point to: the foreign keys are protected.
MODELS_TO_EMPTY = [Receipt, Invoice, PurchaseOrderLine, PurchaseOrder, VendorItemCode, Product, Vendor]


def build_outcomes():
    # Everything runs on the data as shipped and is rolled back, so the working database stays as it was.
    with transaction.atomic():
        for model in MODELS_TO_EMPTY:
            model.objects.all().delete()
        call_command('load_reference_data')
        invoices = [
            invoice_outcome(store_invoice(path.name, path.read_text(encoding='utf-8')))
            for path in sorted(INVOICES_DIR.iterdir())
            if path.suffix in INVOICE_SUFFIXES
        ]
        outcomes = {
            'invoices': invoices,
            'inventory': {product.sku: plain(product.on_hand) for product in Product.objects.order_by('sku')},
            'purchase_orders': {
                purchase_order.po_number: {
                    line.product.sku: plain(line.qty_received)
                    for line in purchase_order.lines.select_related('product').order_by('product__sku')
                }
                for purchase_order in PurchaseOrder.objects.order_by('po_number')
            },
        }
        transaction.set_rollback(True)
    return outcomes


def invoice_outcome(invoice):
    notes = invoice.parse_error or ' '.join(issue.message for issue in invoice.issues.all())
    if invoice.status == InvoiceStatus.RECEIVED:
        notes = RECEIVED_NOTE
    receipts = Receipt.objects.filter(invoice_line__invoice=invoice).select_related('product', 'po_line__purchase_order')
    return {
        'file': invoice.source_name,
        'status': invoice.status,
        'notes': notes,
        'received_lines': [
            {
                'sku': receipt.product.sku,
                'quantity': plain(receipt.quantity),
                'unit': receipt.product.unit,
                'po_number': receipt.po_line.purchase_order.po_number if receipt.po_line else None,
            }
            for receipt in receipts
        ],
    }
