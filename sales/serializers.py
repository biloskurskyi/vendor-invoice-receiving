from decimal import Decimal

from rest_framework import serializers

from sales.models import Discount, Sale, SaleLine, Store
from sales.services import discount_amount, exceeded_limits, needs_owner, sale_totals


class DiscountRequestSerializer(serializers.Serializer):
    percent = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=Decimal('0.01'), max_value=Decimal('100')
    )
    line_id = serializers.IntegerField(required=False, allow_null=True)


class SaleLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SaleLine
        fields = ['id', 'sku', 'description', 'unit_price', 'quantity']


class DiscountSerializer(serializers.ModelSerializer):
    requested_by = serializers.SlugRelatedField(slug_field='username', read_only=True)
    decided_by = serializers.SlugRelatedField(slug_field='username', read_only=True)

    class Meta:
        model = Discount
        fields = ['id', 'line_id', 'percent', 'status', 'requested_by', 'decided_by', 'created_at', 'decided_at']

    def to_representation(self, discount):
        data = super().to_representation(discount)
        data['amount'] = str(discount_amount(discount.sale, discount))
        if discount.status == Discount.Status.PENDING:
            data['above_limits'] = exceeded_limits(discount.requested_by.employee.role, discount.sale, discount)
            data['needs_owner'] = needs_owner(discount.sale, discount)
        return data


class SaleSerializer(serializers.ModelSerializer):
    created_by = serializers.SlugRelatedField(slug_field='username', read_only=True)
    lines = SaleLineSerializer(many=True, read_only=True)
    discounts = DiscountSerializer(many=True, read_only=True)

    class Meta:
        model = Sale
        fields = ['id', 'status', 'created_by', 'created_at', 'completed_at', 'lines', 'discounts']

    def to_representation(self, sale):
        totals = {name: str(amount) for name, amount in sale_totals(sale).items()}
        return super().to_representation(sale) | totals


class StoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Store
        fields = ['name', 'max_discount_amount', 'max_discount_quantity']
        read_only_fields = ['name']
        extra_kwargs = {'max_discount_amount': {'min_value': 0}, 'max_discount_quantity': {'min_value': 0}}
