import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('receiving', '0002_invoices'),
    ]

    operations = [
        migrations.CreateModel(
            name='InvoiceIssue',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(choices=[('vendor_unknown', 'Vendor Unknown'), ('duplicate', 'Duplicate'), ('document_type', 'Document Type'), ('purchase_order', 'Purchase Order'), ('currency', 'Currency'), ('unknown_item', 'Unknown Item'), ('not_on_order', 'Not On Order'), ('unit', 'Unit'), ('unit_converted', 'Unit Converted'), ('quantity', 'Quantity'), ('over_ordered', 'Over Ordered'), ('price', 'Price'), ('serial_numbers', 'Serial Numbers'), ('line_amount', 'Line Amount'), ('subtotal', 'Subtotal'), ('total', 'Total')], max_length=20)),
                ('message', models.TextField()),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.AddField(
            model_name='invoice',
            name='purchase_order',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='receiving.purchaseorder'),
        ),
        migrations.AddField(
            model_name='invoice',
            name='status',
            field=models.CharField(choices=[('unreadable', 'Unreadable'), ('duplicate', 'Duplicate'), ('needs_review', 'Needs Review'), ('matched', 'Matched'), ('received', 'Received'), ('rejected', 'Rejected')], default='needs_review', max_length=20),
        ),
        migrations.AddField(
            model_name='invoice',
            name='vendor',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='receiving.vendor'),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='po_line',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='receiving.purchaseorderline'),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='product',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, to='receiving.product'),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='stock_quantity',
            field=models.DecimalField(blank=True, decimal_places=6, max_digits=12, null=True),
        ),
        migrations.AddField(
            model_name='invoiceline',
            name='suggested_po_line',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name='+', to='receiving.purchaseorderline'),
        ),
        migrations.AddConstraint(
            model_name='invoice',
            constraint=models.UniqueConstraint(condition=models.Q(('status__in', ['needs_review', 'matched', 'received'])), fields=('vendor', 'invoice_number'), name='invoice_number_unique_per_vendor_among_active'),
        ),
        migrations.AddField(
            model_name='invoiceissue',
            name='invoice',
            field=models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='issues', to='receiving.invoice'),
        ),
        migrations.AddField(
            model_name='invoiceissue',
            name='line',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to='receiving.invoiceline'),
        ),
    ]
