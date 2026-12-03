from django.urls import path

from receiving import api, views

urlpatterns = [
    path('api/invoices/', api.InvoiceListCreateView.as_view(), name='api_invoice_list'),
    path('api/invoices/<int:pk>/', api.InvoiceDetailView.as_view(), name='api_invoice_detail'),
    path('', views.InvoiceListView.as_view(), name='invoice_list'),
    path('upload/', views.upload_invoice, name='upload_invoice'),
    path('invoices/<int:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:pk>/approve/', views.approve, name='approve_invoice'),
    path('invoices/<int:pk>/reject/', views.reject, name='reject_invoice'),
    path('stock/', views.ProductListView.as_view(), name='product_list'),
    path('orders/', views.PurchaseOrderListView.as_view(), name='purchaseorder_list'),
]
