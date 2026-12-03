from django.contrib import admin

from receiving.models import (
    Invoice,
    InvoiceCharge,
    InvoiceLine,
    Product,
    PurchaseOrder,
    PurchaseOrderLine,
    Vendor,
    VendorItemCode,
)


class ReadOnlyAdminMixin:
    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Vendor)
class VendorAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['code', 'name', 'country', 'currency', 'ships_on_memo']


@admin.register(Product)
class ProductAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['sku', 'name', 'category', 'unit', 'serialized', 'default_cost', 'on_hand']
    list_filter = ['category']
    search_fields = ['sku', 'name']


@admin.register(VendorItemCode)
class VendorItemCodeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['vendor', 'vendor_item_code', 'product']
    list_filter = ['vendor']


class PurchaseOrderLineInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = PurchaseOrderLine


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['po_number', 'vendor', 'order_date', 'currency', 'status']
    inlines = [PurchaseOrderLineInline]


class InvoiceLineInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = InvoiceLine


class InvoiceChargeInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = InvoiceCharge


@admin.register(Invoice)
class InvoiceAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['source_name', 'invoice_number', 'invoice_date', 'document_type', 'currency', 'total', 'parse_error']
    inlines = [InvoiceLineInline, InvoiceChargeInline]
