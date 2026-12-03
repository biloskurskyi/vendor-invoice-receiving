from decimal import ROUND_HALF_UP, Decimal

from receiving.models import (
    ACTIVE_INVOICE_STATUSES,
    Invoice,
    InvoiceIssue,
    InvoiceStatus,
    Product,
    PurchaseOrder,
    Vendor,
    VendorItemCode,
)

DWT_IN_GRAMS = Decimal('1.55517384')
GRAMS_PER_UNIT = {Product.Unit.GRAM: Decimal(1), Product.Unit.DWT: DWT_IN_GRAMS}
UNIT_BY_UOM = {
    '': Product.Unit.EACH,
    'EA': Product.Unit.EACH,
    'PZ': Product.Unit.EACH,
    'PR': Product.Unit.EACH,
    'G': Product.Unit.GRAM,
    'DWT': Product.Unit.DWT,
}
PAIR_UOM = 'PR'
PURCHASE_DOCUMENT_TYPES = {'', 'INVOICE'}
LEGAL_FORM_WORDS = {'llc', 'inc', 'co', 'srl'}
CENT = Decimal('0.01')
STOCK_QUANTITY_STEP = Decimal('0.000001')
# DecimalField(12, 6) of stock and receipts holds six digits before the point.
STOCK_QUANTITY_LIMIT = Decimal(10) ** 6

Code = InvoiceIssue.Code


def match_invoice(invoice, lines):
    # Locking the order row queues two invoices for one order: the second one is checked after the first is received.
    purchase_order = (
        PurchaseOrder.objects.select_for_update(of=('self',))
        .select_related('vendor')
        .filter(po_number=invoice.po_reference)
        .first()
    )
    invoice.vendor = invoice.purchase_order = None
    if invoice.vendor_name:
        invoice.vendor = find_vendor(invoice.vendor_name)
    elif purchase_order is not None:
        invoice.vendor = purchase_order.vendor
    for line in lines:
        line.product = line.po_line = line.suggested_po_line = line.stock_quantity = None

    if invoice.vendor is None:
        message = f'Vendor "{invoice.vendor_name}" is not in the vendor list.'
        if not invoice.vendor_name:
            message = 'The file names no vendor and no known purchase order to take the vendor from.'
        return InvoiceStatus.NEEDS_REVIEW, [issue(invoice, Code.VENDOR_UNKNOWN, message)]

    original = find_active_invoice_with_same_number(invoice)
    if original is not None:
        message = f'Invoice {invoice.invoice_number} of {invoice.vendor.name} is already here as {original.source_name}.'
        return InvoiceStatus.DUPLICATE, [issue(invoice, Code.DUPLICATE, message)]

    products = {
        code.vendor_item_code: code.product
        for code in VendorItemCode.objects.filter(vendor=invoice.vendor).select_related('product')
    }
    for line in lines:
        line.product = products.get(line.item_code) or line.confirmed_product

    if invoice.document_type not in PURCHASE_DOCUMENT_TYPES:
        message = f'{invoice.document_type} is not a purchase invoice: its goods are not received into own stock.'
        return InvoiceStatus.NEEDS_REVIEW, [issue(invoice, Code.DOCUMENT_TYPE, message)]

    issues = check_purchase_order(invoice, purchase_order)
    issues += check_lines(invoice, lines)
    issues += check_arithmetic(invoice, lines)
    return (InvoiceStatus.NEEDS_REVIEW if issues else InvoiceStatus.MATCHED), issues


def issue(invoice, code, message, line=None):
    if line is not None:
        message = f'Line {line.line_no}: {message}'
    return InvoiceIssue(invoice=invoice, line=line, code=code, message=message)


def plain(number):
    return f'{number.normalize():f}'


def to_cents(amount):
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def to_stock_quantity(quantity):
    return quantity.quantize(STOCK_QUANTITY_STEP, rounding=ROUND_HALF_UP)


def normalized_name(name):
    words = name.lower().replace('.', '').replace(',', '').split()
    return ' '.join(word for word in words if word not in LEGAL_FORM_WORDS)


def find_vendor(name):
    vendors = [vendor for vendor in Vendor.objects.all() if normalized_name(vendor.name) == normalized_name(name)]
    return vendors[0] if len(vendors) == 1 else None


def find_active_invoice_with_same_number(invoice):
    # Locking the vendor row queues two uploads of the same invoice: the second one waits and then sees the first.
    Vendor.objects.select_for_update().get(pk=invoice.vendor.pk)
    return (
        Invoice.objects.filter(
            vendor=invoice.vendor,
            invoice_number=invoice.invoice_number,
            status__in=ACTIVE_INVOICE_STATUSES,
        )
        .exclude(pk=invoice.pk)
        .first()
    )


def check_purchase_order(invoice, purchase_order):
    if purchase_order is None:
        message = f'Purchase order {invoice.po_reference} is not found.'
        if not invoice.po_reference:
            message = 'The invoice names no purchase order.'
        return [issue(invoice, Code.PURCHASE_ORDER, message)]
    if purchase_order.vendor != invoice.vendor:
        message = f'{purchase_order.po_number} was placed with {purchase_order.vendor.name}, not with {invoice.vendor.name}.'
        return [issue(invoice, Code.PURCHASE_ORDER, message)]
    if purchase_order.status != PurchaseOrder.Status.OPEN:
        return [issue(invoice, Code.PURCHASE_ORDER, f'{purchase_order.po_number} is not open.')]

    invoice.purchase_order = purchase_order
    currency = invoice.currency or invoice.vendor.currency
    if currency != purchase_order.currency:
        message = f'The invoice is in {currency}, {purchase_order.po_number} is in {purchase_order.currency}.'
        return [issue(invoice, Code.CURRENCY, message)]
    return []


def check_lines(invoice, lines):
    po_lines = {}
    if invoice.purchase_order is not None:
        po_lines = {po_line.product_id: po_line for po_line in invoice.purchase_order.lines.select_related('product')}
    remaining = {po_line.pk: po_line.qty_ordered - po_line.qty_received for po_line in po_lines.values()}

    issues = []
    for line in lines:
        if line.product is None:
            continue
        stock_price, unit_issues = convert_to_stock_unit(invoice, line)
        issues += unit_issues
        if stock_price is not None and invoice.purchase_order is not None:
            issues += check_against_order(invoice, line, stock_price, po_lines, remaining)

    free_po_lines = set(po_lines.values()) - {line.po_line for line in lines}
    for line in lines:
        if line.product is None:
            issues.append(unknown_item_issue(invoice, line, free_po_lines, remaining))
    return issues


def convert_to_stock_unit(invoice, line):
    product = line.product
    uom = line.uom.upper()
    invoice_unit = UNIT_BY_UOM.get(uom)
    if invoice_unit == product.unit:
        factor = Decimal(1)
    elif invoice_unit in GRAMS_PER_UNIT and product.unit in GRAMS_PER_UNIT:
        factor = GRAMS_PER_UNIT[invoice_unit] / GRAMS_PER_UNIT[product.unit]
    else:
        message = f'Unit "{line.uom}" cannot be turned into {product.unit}, the stock unit of {product.sku}.'
        return None, [issue(invoice, Code.UNIT, message, line)]

    stock_quantity = to_stock_quantity(line.quantity * factor)
    if stock_quantity >= STOCK_QUANTITY_LIMIT:
        message = f'Quantity {plain(stock_quantity)} {product.unit} of {product.sku} is larger than stock can hold.'
        return None, [issue(invoice, Code.QUANTITY, message, line)]

    issues = []
    line.stock_quantity = stock_quantity
    stock_price = line.unit_price
    if factor != 1:
        stock_price = to_cents(line.unit_price / factor)
        message = (
            f'{plain(line.quantity)} {uom} is {plain(line.stock_quantity)} {product.unit} of {product.sku} '
            f'at {stock_price} per {product.unit}; the conversion needs a look.'
        )
        issues.append(issue(invoice, Code.UNIT_CONVERTED, message, line))
    if uom == PAIR_UOM:
        message = f'One pair is counted as one each of {product.sku}; this is an assumption.'
        issues.append(issue(invoice, Code.UNIT, message, line))

    whole = line.stock_quantity == line.stock_quantity.to_integral_value()
    if line.stock_quantity <= 0 or (product.unit == Product.Unit.EACH and not whole):
        message = f'Quantity {plain(line.stock_quantity)} of {product.sku} cannot be received.'
        issues.append(issue(invoice, Code.QUANTITY, message, line))
    if product.serialized and len(line.serial_numbers) != line.stock_quantity:
        message = f'{product.sku} is serialized: {plain(line.stock_quantity)} pieces came with {len(line.serial_numbers)} serial numbers.'
        issues.append(issue(invoice, Code.SERIAL_NUMBERS, message, line))
    return stock_price, issues


def check_against_order(invoice, line, stock_price, po_lines, remaining):
    po_number = invoice.purchase_order.po_number
    po_line = po_lines.get(line.product.pk)
    if po_line is None:
        return [issue(invoice, Code.NOT_ON_ORDER, f'{line.product.sku} is not on {po_number}.', line)]

    issues = []
    line.po_line = po_line
    if line.stock_quantity > remaining[po_line.pk]:
        message = (
            f'{plain(line.stock_quantity)} of {line.product.sku} came, '
            f'only {plain(remaining[po_line.pk])} is still open on {po_number}.'
        )
        issues.append(issue(invoice, Code.OVER_ORDERED, message, line))
    remaining[po_line.pk] -= line.stock_quantity
    if stock_price != po_line.unit_cost:
        message = f'Price {plain(stock_price)} of {line.product.sku} differs from {po_line.unit_cost} on {po_number}.'
        issues.append(issue(invoice, Code.PRICE, message, line))
    return issues


def unknown_item_issue(invoice, line, free_po_lines, remaining):
    message = f'Vendor code {line.item_code} is not in the code table of {invoice.vendor.name}.'
    candidates = [
        po_line
        for po_line in free_po_lines
        if remaining[po_line.pk] == line.quantity and po_line.unit_cost == line.unit_price
    ]
    if len(candidates) == 1:
        line.suggested_po_line = candidates[0]
        message += (
            f' {candidates[0].product.sku} on {invoice.purchase_order.po_number} has the same quantity and price: '
            'a suggestion for a person to confirm.'
        )
    return issue(invoice, Code.UNKNOWN_ITEM, message, line)


def check_arithmetic(invoice, lines):
    issues = []
    for line in lines:
        expected = to_cents(line.quantity * line.unit_price)
        if expected != line.amount:
            message = f'{plain(line.quantity)} x {plain(line.unit_price)} is {expected}, the line says {line.amount}.'
            issues.append(issue(invoice, Code.LINE_AMOUNT, message, line))

    lines_amount = sum((line.amount for line in lines), Decimal(0))
    if invoice.subtotal is not None and lines_amount != invoice.subtotal:
        message = f'The lines add up to {lines_amount}, the subtotal says {invoice.subtotal}.'
        issues.append(issue(invoice, Code.SUBTOTAL, message))

    if invoice.total is not None:
        subtotal = lines_amount if invoice.subtotal is None else invoice.subtotal
        charges_amount = sum((charge.amount for charge in invoice.charges.all()), Decimal(0))
        expected = subtotal + charges_amount + (invoice.tax or Decimal(0))
        if expected != invoice.total:
            message = f'Subtotal, charges and tax add up to {expected}, the total says {invoice.total}.'
            issues.append(issue(invoice, Code.TOTAL, message))
    return issues
