from django.core.exceptions import ValidationError
from rest_framework import generics, permissions, serializers, status
from rest_framework.response import Response

from sales.models import Discount, Sale
from sales.serializers import DiscountRequestSerializer, SaleSerializer, StoreSerializer
from sales.services import apply_discount, change_store_limits, complete_sale

SALES = Sale.objects.select_related('store', 'created_by').prefetch_related(
    'lines', 'discounts__requested_by__employee__role', 'discounts__decided_by'
)


class IsEmployee(permissions.IsAuthenticated):
    message = 'You are not an employee of a store.'

    def has_permission(self, request, view):
        return super().has_permission(request, view) and hasattr(request.user, 'employee')


class SalesAPIView(generics.GenericAPIView):
    permission_classes = [IsEmployee]

    # DRF does not know the Django ValidationError of the services: without this the user gets a 500.
    def handle_exception(self, exc):
        if isinstance(exc, ValidationError):
            exc = serializers.ValidationError({'detail': ' '.join(exc.messages)})
        return super().handle_exception(exc)

    def sale_response(self, sale_id, status_code=status.HTTP_200_OK):
        return Response(SaleSerializer(SALES.get(pk=sale_id)).data, status=status_code)


class SaleView(SalesAPIView):
    def get_queryset(self):
        return Sale.objects.filter(store=self.request.user.employee.store_id)


class SaleDetailView(SaleView):
    def get(self, request, pk):
        return self.sale_response(self.get_object().pk)


class SaleDiscountView(SaleView):
    def post(self, request, pk):
        sale = self.get_object()
        serializer = DiscountRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        apply_discount(sale, request.user, **serializer.validated_data)
        return self.sale_response(sale.pk, status.HTTP_201_CREATED)


class SaleCompleteView(SaleView):
    def post(self, request, pk):
        sale = self.get_object()
        complete_sale(sale)
        return self.sale_response(sale.pk)


class DiscountDecisionView(SalesAPIView):
    decide = None

    def get_queryset(self):
        return Discount.objects.filter(sale__store=self.request.user.employee.store_id)

    def post(self, request, pk):
        discount = self.get_object()
        self.decide(discount, request.user)
        return self.sale_response(discount.sale_id)


class StoreView(SalesAPIView):
    def get(self, request):
        return Response(StoreSerializer(request.user.employee.store).data)

    def patch(self, request):
        store = request.user.employee.store
        serializer = StoreSerializer(store, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        change_store_limits(store, request.user, serializer.validated_data)
        return Response(StoreSerializer(store).data)
