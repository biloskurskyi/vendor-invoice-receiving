from django.contrib import admin

from receiving.admin import ReadOnlyAdminMixin
from sales.models import Discount, Employee, Role, Sale, SaleLine, Store


@admin.register(Role)
class RoleAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['name', 'max_percent']


@admin.register(Store)
class StoreAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['name', 'max_discount_amount', 'max_discount_quantity']


@admin.register(Employee)
class EmployeeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['user', 'role', 'store']


class SaleLineInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = SaleLine


class DiscountInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = Discount


@admin.register(Sale)
class SaleAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ['id', 'store', 'created_by', 'status', 'created_at', 'completed_at']
    list_filter = ['status']
    inlines = [SaleLineInline, DiscountInline]
