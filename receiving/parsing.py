import csv
import io
import json
import re
from decimal import Decimal
from pathlib import PurePath

from django import forms
from django.core.exceptions import ValidationError

from receiving.models import Invoice, InvoiceCharge, InvoiceLine

CSV_COLUMNS = {
    'invoice no': 'invoice_number',
    'invoice': 'invoice_number',
    'numero': 'invoice_number',
    'invoice date': 'invoice_date',
    'date': 'invoice_date',
    'data': 'invoice_date',
    'customer po': 'po_reference',
    'po': 'po_reference',
    'rif. ordine': 'po_reference',
    'currency': 'currency',
    'valuta': 'currency',
    'item': 'item_code',
    'code': 'item_code',
    'codice': 'item_code',
    'description': 'description',
    'descrizione': 'description',
    'qty': 'quantity',
    'q.ta': 'quantity',
    'um': 'uom',
    'u.m.': 'uom',
    'price': 'unit_price',
    'prezzo': 'unit_price',
    'ext price': 'amount',
    'amount': 'amount',
    'importo': 'amount',
    'freight': 'freight',
    'invoice total': 'total',
}
REQUIRED_CSV_FIELDS = ['invoice_number', 'invoice_date', 'item_code', 'quantity', 'unit_price', 'amount']
REPEATED_CSV_FIELDS = ['invoice_number', 'invoice_date', 'po_reference', 'currency', 'freight', 'total']
NUMBER_CSV_FIELDS = ['quantity', 'unit_price', 'amount', 'freight', 'total']
CHARGE_CODES = {'FREIGHT', 'SPED'}
TOTAL_LABELS = {'TOTAL', 'TOTALE'}


def parse_invoice(file_name, text):
    suffix = PurePath(file_name).suffix.lower()
    if suffix == '.json':
        invoice, lines, charges = parse_json(text)
    elif suffix == '.csv':
        invoice, lines, charges = parse_csv(text)
    else:
        raise ValidationError('Only .json and .csv invoice files are supported.')

    invoice.source_name = file_name
    invoice.source_text = text
    clean(invoice, 'Invoice')
    if not invoice.invoice_number or not invoice.invoice_date:
        raise ValidationError('The invoice number or the invoice date is missing.')
    if not lines:
        raise ValidationError('The invoice has no item lines.')
    for number, line in enumerate(lines, start=1):
        clean(line, f'Line {number}')
    for charge in charges:
        clean(charge, 'Charge')
    return invoice, lines, charges


def clean(instance, label):
    try:
        instance.clean_fields(exclude={'invoice'})
    except ValidationError as error:
        details = '; '.join(f'{field}: {" ".join(messages)}' for field, messages in error.message_dict.items())
        raise ValidationError(f'{label}: {details}') from error


def parse_json(text):
    try:
        data = json.loads(text, parse_float=Decimal)
    # ValueError also covers an integer of more than 4300 digits; RecursionError covers deeply nested brackets.
    except (ValueError, RecursionError) as error:
        raise ValidationError(f'The file is not valid JSON: {error}') from error

    if not isinstance(data, dict):
        raise ValidationError('The JSON file is not an invoice object.')
    vendor = data.get('vendor') or {}
    line_items = data.get('lines') or []
    charge_items = data.get('charges') or []
    if not (
        isinstance(vendor, dict)
        and isinstance(line_items, list)
        and isinstance(charge_items, list)
        and all(isinstance(item, dict) for item in line_items + charge_items)
    ):
        raise ValidationError('The JSON file does not have the vendor, lines and charges of an invoice.')
    if not isinstance(data.get('invoice_date'), str | None):
        raise ValidationError('The invoice date of the JSON file is not text.')
    numbers = [data.get(field) for field in ('subtotal', 'tax', 'total')]
    numbers += [item.get(field) for item in line_items for field in ('line_no', 'quantity', 'unit_price', 'amount')]
    numbers += [item.get('amount') for item in charge_items]
    if any(isinstance(number, bool) for number in numbers):
        raise ValidationError('A number of the JSON file is true or false, not a number.')
    # int() of 1E+1000000 or Infinity would take minutes or fail outside the model's checks.
    if not all(type(item.get('line_no')) is int for item in line_items):
        raise ValidationError('A line number of the JSON file is not a whole number.')
    for item in line_items:
        serial_numbers = item.get('serial_numbers') or []
        if not (isinstance(serial_numbers, list) and all(isinstance(number, str) for number in serial_numbers)):
            raise ValidationError('The serial numbers of a line of the JSON file are not a list of text values.')

    invoice = Invoice(
        document_type=data.get('document_type') or '',
        vendor_name=vendor.get('name') or '',
        invoice_number=data.get('invoice_number') or '',
        invoice_date=data.get('invoice_date'),
        currency=data.get('currency') or '',
        po_reference=data.get('po_reference') or '',
        subtotal=data.get('subtotal'),
        tax=data.get('tax'),
        total=data.get('total'),
        notes=data.get('notes') or '',
    )
    lines = [
        InvoiceLine(
            invoice=invoice,
            line_no=item.get('line_no'),
            item_code=item.get('item_code') or '',
            description=item.get('description') or '',
            quantity=item.get('quantity'),
            uom=item.get('uom') or '',
            unit_price=item.get('unit_price'),
            amount=item.get('amount'),
            serial_numbers=item.get('serial_numbers') or [],
        )
        for item in line_items
    ]
    charges = [
        InvoiceCharge(invoice=invoice, charge_type=item.get('type') or '', amount=item.get('amount'))
        for item in charge_items
    ]
    return invoice, lines, charges


def parse_csv(text):
    rows = read_csv_rows(text)
    item_rows, charge_rows, total_rows = [], [], []
    for row in rows:
        if row['item_code'].upper() in CHARGE_CODES:
            charge_rows.append(row)
        elif not row['item_code'] and row.get('description', '').upper() in TOTAL_LABELS:
            total_rows.append(row)
        else:
            item_rows.append(row)
    if len(total_rows) > 1:
        raise ValidationError('The CSV file has more than one total row.')

    repeated = {}
    for field in REPEATED_CSV_FIELDS:
        values = {row[field] for row in rows if field in row}
        if len(values) > 1:
            raise ValidationError(f'{field} is not the same in every row of the CSV file.')
        repeated[field] = values.pop() if values else ''
    total_text = repeated['total'] or (total_rows[0]['amount'] if total_rows else '')

    decimal_comma = uses_decimal_comma([row[field] for row in rows for field in NUMBER_CSV_FIELDS if field in row])

    invoice = Invoice(
        invoice_number=repeated['invoice_number'],
        invoice_date=to_date(repeated['invoice_date'], decimal_comma),
        currency=repeated['currency'],
        po_reference=repeated['po_reference'],
        total=to_number_text(total_text, decimal_comma),
    )
    lines = [
        InvoiceLine(
            invoice=invoice,
            line_no=number,
            item_code=row['item_code'],
            description=row.get('description', ''),
            quantity=to_number_text(row['quantity'], decimal_comma),
            uom=row.get('uom', ''),
            unit_price=to_number_text(row['unit_price'], decimal_comma),
            amount=to_number_text(row['amount'], decimal_comma),
        )
        for number, row in enumerate(item_rows, start=1)
    ]
    charges = [
        InvoiceCharge(
            invoice=invoice,
            charge_type=row['item_code'].upper(),
            amount=to_number_text(row['amount'], decimal_comma),
        )
        for row in charge_rows
    ]
    if repeated['freight']:
        charges.append(
            InvoiceCharge(invoice=invoice, charge_type='FREIGHT', amount=to_number_text(repeated['freight'], decimal_comma))
        )
    return invoice, lines, charges


def read_csv_rows(text):
    header = text.partition('\n')[0]
    delimiter = ';' if header.count(';') > header.count(',') else ','
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    try:
        raw_rows = list(reader)
    except csv.Error as error:
        raise ValidationError(f'The file is not readable CSV: {error}') from error
    if not reader.fieldnames:
        raise ValidationError('The CSV file is empty.')

    fields = {name: CSV_COLUMNS.get(name.strip().lower()) for name in reader.fieldnames}
    known = [field for field in fields.values() if field]
    if len(known) != len(set(known)):
        raise ValidationError('Two columns of the CSV file mean the same field.')
    missing = [field for field in REQUIRED_CSV_FIELDS if field not in known]
    if missing:
        raise ValidationError(f'The CSV columns are not recognised; nothing found for: {", ".join(missing)}.')

    rows = []
    for number, raw_row in enumerate(raw_rows, start=2):
        if None in raw_row or None in raw_row.values():
            raise ValidationError(f'Row {number} of the CSV file has a different number of cells than the header.')
        rows.append({fields[name]: value.strip() for name, value in raw_row.items() if fields[name]})
    return rows


def uses_decimal_comma(numbers):
    comma = any(re.search(r',\d{1,2}$', number) for number in numbers)
    point = any(re.search(r'\.\d{1,2}$', number) for number in numbers)
    if comma and point:
        raise ValidationError('The numbers of the CSV file mix a decimal comma and a decimal point.')
    if comma or point:
        return comma
    return None


def to_number_text(value, decimal_comma):
    if not value:
        return None
    if decimal_comma is None:
        if ',' in value or '.' in value:
            raise ValidationError(f'Cannot tell the decimal separator from the thousands separator in {value}.')
        return value
    if decimal_comma:
        return value.replace('.', '').replace(',', '.')
    return value.replace(',', '')


def to_date(value, decimal_comma):
    if '/' not in value:
        return value
    if decimal_comma is None:
        raise ValidationError(f'Cannot tell the day from the month in {value}.')
    date_format = '%d/%m/%Y' if decimal_comma else '%m/%d/%Y'
    return forms.DateField(
        input_formats=[date_format],
        error_messages={'invalid': f'{value} is not a valid date.'},
    ).clean(value)
