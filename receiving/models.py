from django.db import models
from django.db.models import Q


class Vendor(models.Model):
    code = models.CharField(max_length=10, unique=True)
    name = models.CharField(max_length=200)
    country = models.CharField(max_length=2)
    currency = models.CharField(max_length=3)
    ships_on_memo = models.BooleanField()

    def __str__(self):
        return f'{self.code} {self.name}'


class Product(models.Model):
    class Unit(models.TextChoices):
        EACH = 'each'
        GRAM = 'gram'
        DWT = 'dwt'

    sku = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=50)
    unit = models.CharField(max_length=10, choices=Unit)
    serialized = models.BooleanField()
    default_cost = models.DecimalField(max_digits=12, decimal_places=2)
    on_hand = models.DecimalField(max_digits=12, decimal_places=6)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(on_hand__gte=0), name='product_on_hand_not_negative'),
        ]

    def __str__(self):
        return self.sku


class VendorItemCode(models.Model):
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT)
    vendor_item_code = models.CharField(max_length=50)
    product = models.ForeignKey(Product, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['vendor', 'vendor_item_code'], name='vendor_item_code_unique_per_vendor'),
        ]

    def __str__(self):
        return self.vendor_item_code


class PurchaseOrder(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open'
        CLOSED = 'closed'

    po_number = models.CharField(max_length=20, unique=True)
    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT)
    order_date = models.DateField()
    currency = models.CharField(max_length=3)
    status = models.CharField(max_length=10, choices=Status)

    def __str__(self):
        return self.po_number


class PurchaseOrderLine(models.Model):
    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name='lines')
    product = models.ForeignKey(Product, on_delete=models.PROTECT)
    qty_ordered = models.DecimalField(max_digits=12, decimal_places=6)
    qty_received = models.DecimalField(max_digits=12, decimal_places=6)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['purchase_order', 'product'], name='po_line_unique_product_per_po'),
            models.CheckConstraint(condition=Q(qty_ordered__gt=0), name='po_line_qty_ordered_positive'),
            models.CheckConstraint(condition=Q(qty_received__gte=0), name='po_line_qty_received_not_negative'),
        ]

    def __str__(self):
        return f'{self.purchase_order} {self.product}'


class Invoice(models.Model):
    source_name = models.CharField(max_length=255)
    source_text = models.TextField()
    parse_error = models.TextField(blank=True)
    document_type = models.CharField(max_length=20, blank=True)
    vendor_name = models.CharField(max_length=200, blank=True)
    invoice_number = models.CharField(max_length=50, blank=True)
    invoice_date = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    po_reference = models.CharField(max_length=20, blank=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    tax = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    total = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(parse_error='') | (~Q(invoice_number='') & Q(invoice_date__isnull=False)),
                name='invoice_is_read_or_has_parse_error',
            ),
        ]

    def __str__(self):
        return f'{self.source_name} {self.invoice_number}'


class InvoiceLine(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='lines')
    line_no = models.PositiveIntegerField()
    item_code = models.CharField(max_length=50, blank=True)
    description = models.CharField(max_length=255, blank=True)
    quantity = models.DecimalField(max_digits=12, decimal_places=6)
    uom = models.CharField(max_length=10, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=6)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    serial_numbers = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['line_no']

    def __str__(self):
        return f'{self.invoice} line {self.line_no}'


class InvoiceCharge(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name='charges')
    charge_type = models.CharField(max_length=50)
    amount = models.DecimalField(max_digits=12, decimal_places=2)

    def __str__(self):
        return f'{self.invoice} {self.charge_type}'
