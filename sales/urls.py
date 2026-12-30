from django.urls import path

from sales import api, services

urlpatterns = [
    path('api/sales/<int:pk>/', api.SaleDetailView.as_view(), name='api_sale_detail'),
    path('api/sales/<int:pk>/discounts/', api.SaleDiscountView.as_view(), name='api_sale_discount'),
    path('api/sales/<int:pk>/complete/', api.SaleCompleteView.as_view(), name='api_sale_complete'),
    path(
        'api/discounts/<int:pk>/approve/',
        api.DiscountDecisionView.as_view(decide=services.approve_discount),
        name='api_discount_approve',
    ),
    path(
        'api/discounts/<int:pk>/reject/',
        api.DiscountDecisionView.as_view(decide=services.reject_discount),
        name='api_discount_reject',
    ),
    path(
        'api/discounts/<int:pk>/cancel/',
        api.DiscountDecisionView.as_view(decide=services.cancel_discount),
        name='api_discount_cancel',
    ),
    path('api/store/', api.StoreView.as_view(), name='api_store'),
]
