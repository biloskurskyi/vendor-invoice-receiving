from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from sales.models import Discount, Role, Sale

ACTIVE_DISCOUNT_STATUSES = [Discount.Status.PENDING, Discount.Status.APPROVED]


@transaction.atomic
def apply_discount(sale, user, percent, line_id=None):
    lock_open_sale(sale)
    if line_id is not None and not sale.lines.filter(pk=line_id).exists():
        raise ValidationError('This line is not in the sale.')

    for active in sale.discounts.filter(status__in=ACTIVE_DISCOUNT_STATUSES):
        if (active.line_id is None) != (line_id is None):
            raise ValidationError(
                'A sale has one discount for the whole sale or discounts for items, not both. Cancel the first one.'
            )
        if active.line_id != line_id:
            continue
        if active.status == Discount.Status.PENDING:
            raise ValidationError('A discount already waits for approval here. Approve, reject or cancel it first.')
        if percent <= active.percent:
            raise ValidationError(f'There is already a discount of {active.percent}%. A new one must be higher.')

    discount = Discount(
        sale=sale, line_id=line_id, percent=percent, status=Discount.Status.PENDING, requested_by=user
    )
    if exceeded_limits(user.employee.role, sale, discount):
        discount.save()
    else:
        save_approved(sale, discount, user)


@transaction.atomic
def approve_discount(discount, user):
    sale = lock_pending_discount(discount)
    exceeded = exceeded_limits(user.employee.role, sale, discount)
    if exceeded:
        raise PermissionDenied(f'You cannot approve this discount. It is above your limit for: {", ".join(exceeded)}.')
    save_approved(sale, discount, user)


@transaction.atomic
def reject_discount(discount, user):
    lock_pending_discount(discount)
    if not has_higher_limit(user.employee.role, discount.requested_by.employee.role):
        raise PermissionDenied('Only a person with a higher limit than the person who asked can reject this discount.')
    save_decision(discount, Discount.Status.REJECTED, user)


@transaction.atomic
def cancel_discount(discount, user):
    lock_open_sale(discount.sale)
    discount.refresh_from_db()
    if discount.status not in ACTIVE_DISCOUNT_STATUSES:
        raise ValidationError(f'A discount that is {discount.status} cannot be cancelled.')
    save_decision(discount, Discount.Status.CANCELLED, user)


@transaction.atomic
def complete_sale(sale):
    lock_open_sale(sale)
    if sale.discounts.filter(status=Discount.Status.PENDING).exists():
        raise ValidationError('A discount waits for approval. Approve, reject or cancel it before completing the sale.')
    sale.status = Sale.Status.COMPLETED
    sale.completed_at = timezone.now()
    sale.save(update_fields=['status', 'completed_at'])


def change_store_limits(store, user, limits):
    if user.employee.role.max_percent is not None:
        raise PermissionDenied('Only the owner can change the limits of the store.')
    for name, value in limits.items():
        setattr(store, name, value)
    store.save(update_fields=list(limits))


def lock_open_sale(sale):
    sale.refresh_from_db(from_queryset=Sale.objects.select_for_update())
    if sale.status != Sale.Status.OPEN:
        raise ValidationError('The sale is completed and cannot be changed.')


def lock_pending_discount(discount):
    sale = discount.sale
    lock_open_sale(sale)
    discount.refresh_from_db()
    if discount.status != Discount.Status.PENDING:
        raise ValidationError(f'A discount that is {discount.status} cannot be decided again.')
    return sale


def save_approved(sale, discount, user):
    # The old discount goes first: the database allows only one approved discount for the same target.
    sale.discounts.filter(line_id=discount.line_id, status=Discount.Status.APPROVED).update(
        status=Discount.Status.REPLACED
    )
    save_decision(discount, Discount.Status.APPROVED, user)


def save_decision(discount, status, user):
    discount.status = status
    discount.decided_by = user
    discount.decided_at = timezone.now()
    discount.save()


def has_higher_limit(role, other):
    if other.max_percent is None:
        return False
    return role.max_percent is None or role.max_percent > other.max_percent


def exceeded_limits(role, sale, discount):
    if role.max_percent is None:
        return []

    # The store limits are for the whole sale, so many small item discounts cannot pass them together.
    counted = [other for other in approved_discounts(sale) if other.line_id != discount.line_id] + [discount]
    amount = sum(discount_amount(sale, each) for each in counted)
    quantity = sum(line.quantity for each in counted for line in discounted_lines(sale, each))

    exceeded = []
    if discount.percent > role.max_percent:
        exceeded.append('percent')
    if sale.store.max_discount_amount is not None and amount > sale.store.max_discount_amount:
        exceeded.append('amount')
    if sale.store.max_discount_quantity is not None and quantity > sale.store.max_discount_quantity:
        exceeded.append('quantity')
    return exceeded


def needs_owner(sale, discount):
    return all(exceeded_limits(role, sale, discount) for role in Role.objects.filter(max_percent__isnull=False))


def approved_discounts(sale):
    return [discount for discount in sale.discounts.all() if discount.status == Discount.Status.APPROVED]


def discounted_lines(sale, discount):
    return [line for line in sale.lines.all() if discount.line_id in (None, line.pk)]


def lines_total(lines):
    return sum((line.unit_price * line.quantity for line in lines), Decimal('0.00'))


def discount_amount(sale, discount):
    exact = lines_total(discounted_lines(sale, discount)) * discount.percent / 100
    return exact.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def sale_totals(sale):
    subtotal = lines_total(sale.lines.all())
    discount = sum((discount_amount(sale, each) for each in approved_discounts(sale)), Decimal('0.00'))
    return {'subtotal': subtotal, 'discount': discount, 'total': subtotal - discount}
