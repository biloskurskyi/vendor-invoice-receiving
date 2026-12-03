from rest_framework import serializers

from receiving.models import Invoice, InvoiceCharge, InvoiceIssue, InvoiceLine


class InvoiceLineSerializer(serializers.ModelSerializer):
    product = serializers.SlugRelatedField(slug_field='sku', read_only=True)

    class Meta:
        model = InvoiceLine
        fields = [
            'line_no', 'item_code', 'description', 'quantity', 'uom', 'unit_price', 'amount', 'serial_numbers',
            'product', 'stock_quantity',
        ]


class InvoiceChargeSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceCharge
        fields = ['charge_type', 'amount']


class InvoiceIssueSerializer(serializers.ModelSerializer):
    line_no = serializers.IntegerField(source='line.line_no', default=None)

    class Meta:
        model = InvoiceIssue
        fields = ['code', 'message', 'line_no']


class InvoiceSerializer(serializers.ModelSerializer):
    vendor = serializers.SlugRelatedField(slug_field='code', read_only=True)
    purchase_order = serializers.SlugRelatedField(slug_field='po_number', read_only=True)
    lines = InvoiceLineSerializer(many=True, read_only=True)
    charges = InvoiceChargeSerializer(many=True, read_only=True)
    issues = InvoiceIssueSerializer(many=True, read_only=True)

    class Meta:
        model = Invoice
        fields = [
            'id', 'source_name', 'status', 'parse_error', 'document_type', 'vendor', 'invoice_number', 'invoice_date',
            'currency', 'purchase_order', 'subtotal', 'tax', 'total', 'notes', 'created_at', 'decided_at',
            'lines', 'charges', 'issues',
        ]
