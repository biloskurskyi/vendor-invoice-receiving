import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name='Vendor',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=10, unique=True)),
                ('name', models.CharField(max_length=200)),
                ('country', models.CharField(max_length=2)),
                ('currency', models.CharField(max_length=3)),
                ('ships_on_memo', models.BooleanField()),
            ],
        ),
        migrations.CreateModel(
            name='Product',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sku', models.CharField(max_length=20, unique=True)),
                ('name', models.CharField(max_length=200)),
                ('category', models.CharField(max_length=50)),
                ('unit', models.CharField(choices=[('each', 'Each'), ('gram', 'Gram'), ('dwt', 'Dwt')], max_length=10)),
                ('serialized', models.BooleanField()),
                ('default_cost', models.DecimalField(decimal_places=2, max_digits=12)),
                ('on_hand', models.DecimalField(decimal_places=6, max_digits=12)),
            ],
            options={
                'constraints': [models.CheckConstraint(condition=models.Q(('on_hand__gte', 0)), name='product_on_hand_not_negative')],
            },
        ),
        migrations.CreateModel(
            name='PurchaseOrder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('po_number', models.CharField(max_length=20, unique=True)),
                ('order_date', models.DateField()),
                ('currency', models.CharField(max_length=3)),
                ('status', models.CharField(choices=[('open', 'Open'), ('closed', 'Closed')], max_length=10)),
                ('vendor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='receiving.vendor')),
            ],
        ),
        migrations.CreateModel(
            name='PurchaseOrderLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('qty_ordered', models.DecimalField(decimal_places=6, max_digits=12)),
                ('qty_received', models.DecimalField(decimal_places=6, max_digits=12)),
                ('unit_cost', models.DecimalField(decimal_places=2, max_digits=12)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='receiving.product')),
                ('purchase_order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='lines', to='receiving.purchaseorder')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('purchase_order', 'product'), name='po_line_unique_product_per_po'), models.CheckConstraint(condition=models.Q(('qty_ordered__gt', 0)), name='po_line_qty_ordered_positive'), models.CheckConstraint(condition=models.Q(('qty_received__gte', 0)), name='po_line_qty_received_not_negative')],
            },
        ),
        migrations.CreateModel(
            name='VendorItemCode',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('vendor_item_code', models.CharField(max_length=50)),
                ('product', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='receiving.product')),
                ('vendor', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to='receiving.vendor')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('vendor', 'vendor_item_code'), name='vendor_item_code_unique_per_vendor')],
            },
        ),
    ]
