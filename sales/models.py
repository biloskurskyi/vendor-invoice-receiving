from django.conf import settings
from django.db import models
from django.db.models import Q


class Role(models.Model):
    name = models.CharField(max_length=20, unique=True)
    max_percent = models.DecimalField(
        max_digits=5, decimal_places=2, null=True, blank=True, help_text='Empty means no limit.'
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(max_percent__gte=0) & Q(max_percent__lte=100), name='role_max_percent_from_0_to_100'
            ),
        ]

    def __str__(self):
        return self.name


class Store(models.Model):
    name = models.CharField(max_length=200)
    max_discount_amount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, help_text='Empty means no limit.'
    )
    max_discount_quantity = models.DecimalField(
        max_digits=12, decimal_places=0, null=True, blank=True, help_text='Empty means no limit.'
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(max_discount_amount__gte=0), name='store_max_discount_amount_not_negative'
            ),
            models.CheckConstraint(
                condition=Q(max_discount_quantity__gte=0), name='store_max_discount_quantity_not_negative'
            ),
        ]

    def __str__(self):
        return self.name


class Employee(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    role = models.ForeignKey(Role, on_delete=models.PROTECT)
    store = models.ForeignKey(Store, on_delete=models.PROTECT)

    def __str__(self):
        return f'{self.user} ({self.role})'


class Sale(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open'
        COMPLETED = 'completed'

    store = models.ForeignKey(Store, on_delete=models.PROTECT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=Status, default=Status.OPEN)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status='open', completed_at__isnull=True)
                | Q(status='completed', completed_at__isnull=False),
                name='sale_completed_at_only_when_completed',
            ),
        ]

    def __str__(self):
        return f'Sale {self.pk}'


class SaleLine(models.Model):
    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name='lines')
    sku = models.CharField(max_length=20)
    description = models.CharField(max_length=255)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    unit_cost = models.DecimalField(max_digits=12, decimal_places=2)
    quantity = models.DecimalField(max_digits=12, decimal_places=0)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name='sale_line_quantity_positive'),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name='sale_line_unit_price_not_negative'),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name='sale_line_unit_cost_not_negative'),
        ]

    def __str__(self):
        return f'{self.sku} {self.description}'


class Discount(models.Model):
    class Status(models.TextChoices):
        PENDING = 'pending'
        APPROVED = 'approved'
        REJECTED = 'rejected'
        REPLACED = 'replaced'
        CANCELLED = 'cancelled'

    sale = models.ForeignKey(Sale, on_delete=models.PROTECT, related_name='discounts')
    line = models.ForeignKey(
        SaleLine, on_delete=models.PROTECT, null=True, blank=True, help_text='Empty means the whole sale.'
    )
    percent = models.DecimalField(max_digits=5, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='+')
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='+'
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['id']
        constraints = [
            models.CheckConstraint(
                condition=Q(percent__gt=0) & Q(percent__lte=100), name='discount_percent_above_0_to_100'
            ),
            # nulls_distinct=False: a whole-sale discount has no line, and by default two empty lines are not equal.
            models.UniqueConstraint(
                fields=['sale', 'line'],
                condition=Q(status='pending'),
                nulls_distinct=False,
                name='discount_one_pending_per_target',
            ),
            models.UniqueConstraint(
                fields=['sale', 'line'],
                condition=Q(status='approved'),
                nulls_distinct=False,
                name='discount_one_approved_per_target',
            ),
        ]

    def __str__(self):
        return f'{self.percent}% on {self.line or self.sale}'
