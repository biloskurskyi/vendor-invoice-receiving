from datetime import date
from decimal import Decimal

import pytest
from django.conf import settings
from django.db.models import Sum

from receiving.models import Invoice
from receiving.services import store_invoice

pytestmark = pytest.mark.django_db

INVOICES_DIR = settings.BASE_DIR / 'data' / 'invoices'


def store_sample(name):
    return store_invoice(name, (INVOICES_DIR / name).read_text(encoding='utf-8'))


# A format that is read wrongly or not at all would leave a sample invoice with missing or wrong lines.
@pytest.mark.parametrize(
    ('name', 'line_count', 'lines_amount'),
    [
        ('inv_01.json', 3, '2050.00'),
        ('inv_02.json', 3, '2750.00'),
        ('inv_03.csv', 3, '2050.00'),
        ('inv_04.json', 3, '1039.50'),
        ('inv_05.json', 2, '8000.00'),
        ('inv_06.csv', 3, '955.00'),
        ('inv_07.json', 2, '2820.00'),
        ('inv_08.json', 1, '4536.00'),
        ('inv_09.json', 1, '4350.00'),
        ('inv_10.json', 1, '1866.25'),
        ('inv_11.json', 1, '-92.50'),
        ('inv_12.csv', 3, '3377.00'),
    ],
)
def test_every_sample_file_is_read_with_all_its_lines(name, line_count, lines_amount):
    invoice = store_sample(name)

    assert invoice.parse_error == ''
    assert invoice.source_text == (INVOICES_DIR / name).read_text(encoding='utf-8')
    assert invoice.lines.count() == line_count
    assert invoice.lines.aggregate(Sum('amount'))['amount__sum'] == Decimal(lines_amount)


# "1.125,00" read the American way is 1.125 and "2,085.00" read the European way is 2.085: a thousand times off.
def test_thousands_separators_follow_the_number_style_of_the_file():
    italian = store_sample('inv_12.csv')
    american = store_sample('inv_03.csv')

    assert italian.lines.get(line_no=1).amount == Decimal('1125.00')
    assert italian.total == Decimal('3422.00')
    assert american.total == Decimal('2085.00')


# 04/05/2026 is 4 May in an Italian file and 11/03/2026 is 3 November in an American one; swapping them shifts the date by months.
def test_day_and_month_order_follows_the_number_style_of_the_file():
    assert store_sample('inv_12.csv').invoice_date == date(2026, 5, 4)
    assert store_sample('inv_03.csv').invoice_date == date(2026, 11, 3)


# The freight column of inv_03 repeats on each of its three rows; adding it up would charge 105 instead of 35.
def test_freight_repeated_on_every_csv_row_is_counted_once():
    charges = store_sample('inv_03.csv').charges.all()

    assert [(charge.charge_type, charge.amount) for charge in charges] == [('FREIGHT', Decimal('35.00'))]


# A freight or total row taken for merchandise becomes an "unknown product" or, worse, stock.
def test_charge_and_total_rows_are_not_item_lines():
    with_freight_row = store_sample('inv_06.csv')
    with_total_row = store_sample('inv_12.csv')

    assert [line.item_code for line in with_freight_row.lines.all()] == ['HS-WR10', 'HS-CG-FS', 'HS-JR5-SS']
    assert with_freight_row.charges.get().amount == Decimal('22.50')
    assert [line.item_code for line in with_total_row.lines.all()] == ['LG-ORC-15Y', 'LG-SIG18', 'LG-HUG10-Y']
    assert with_total_row.charges.get().charge_type == 'SPED'


# The parser must work by format rules, not by knowing the twelve samples: this layout is in none of them.
def test_csv_layout_that_is_not_among_the_samples_is_read():
    text = (
        'Importo;Codice;Q.ta;Prezzo;Data;Numero\n'
        '1.250,50;AB-1;2;625,25;07/08/2026;F-77\n'
        '90,00;AB-2;3;30,00;07/08/2026;F-77\n'
    )

    invoice = store_invoice('new_vendor.csv', text)

    assert invoice.parse_error == ''
    assert (invoice.invoice_number, invoice.invoice_date) == ('F-77', date(2026, 8, 7))
    first = invoice.lines.get(line_no=1)
    assert (first.item_code, first.quantity, first.unit_price, first.amount) == (
        'AB-1',
        Decimal('2'),
        Decimal('625.25'),
        Decimal('1250.50'),
    )


# A file the system cannot read must stay visible with its reason and must never turn into guessed lines,
# a server error or minutes of work.
@pytest.mark.parametrize(
    ('name', 'text'),
    [
        ('broken.json', '{"invoice_number": "1", '),
        ('unknown_columns.csv', 'Rechnung,Menge\n4711,2\n'),
        ('word_for_number.csv', 'INVOICE,DATE,CODE,QTY,PRICE,AMOUNT\nA-1,2026-11-12,X-1,two,1.10,2.20\n'),
        ('extra_cell.csv', 'INVOICE,DATE,CODE,QTY,PRICE,AMOUNT\nA-1,2026-11-12,X-1,2,1.10,2.20,9.99\n'),
        ('scan.pdf', '%PDF-1.7'),
        (
            'date_as_number.json',
            '{"invoice_number": "A-1", "invoice_date": 20261112, "lines": [{"line_no": 1, "item_code": "X-1", "quantity": 3, "unit_price": 1.10, "amount": 3.30, "serial_numbers": []}]}',
        ),
        (
            'serial_numbers_as_text.json',
            '{"invoice_number": "A-1", "invoice_date": "2026-11-12", "lines": [{"line_no": 1, "item_code": "X-1", "quantity": 3, "unit_price": 1.10, "amount": 3.30, "serial_numbers": "ABC"}]}',
        ),
        (
            'quantity_as_true.json',
            '{"invoice_number": "A-1", "invoice_date": "2026-11-12", "lines": [{"line_no": 1, "item_code": "X-1", "quantity": true, "unit_price": 1.10, "amount": 1.10, "serial_numbers": []}]}',
        ),
        ('deep_nesting.json', '[' * 100_000 + ']' * 100_000),
        ('huge_integer.json', '{"invoice_number": "A-1", "total": ' + '1' * 5000 + '}'),
        (
            'line_no_infinity.json',
            '{"invoice_number": "A-1", "invoice_date": "2026-11-12", "lines": [{"line_no": Infinity, "item_code": "X-1", "quantity": 1, "unit_price": 1.10, "amount": 1.10, "serial_numbers": []}]}',
        ),
        (
            'line_no_huge_exponent.json',
            '{"invoice_number": "A-1", "invoice_date": "2026-11-12", "lines": [{"line_no": 1E+1000000, "item_code": "X-1", "quantity": 1, "unit_price": 1.10, "amount": 1.10, "serial_numbers": []}]}',
        ),
    ],
)
def test_unreadable_file_is_kept_with_its_reason_and_no_lines(name, text):
    invoice = store_invoice(name, text)

    assert invoice.parse_error != ''
    assert invoice.source_text == text
    assert invoice.lines.count() == 0
    assert Invoice.objects.count() == 1


# PostgreSQL rounds 840.005 to 840.01 on insert without a word; the extra digit has to be refused before saving.
def test_amount_with_more_digits_than_the_column_holds_is_refused_not_rounded():
    text = (INVOICES_DIR / 'inv_01.json').read_text(encoding='utf-8').replace('"amount": 840.00', '"amount": 840.005')

    invoice = store_invoice('inv_01.json', text)

    assert 'amount' in invoice.parse_error
    assert invoice.lines.count() == 0
