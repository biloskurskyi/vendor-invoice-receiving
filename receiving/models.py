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
