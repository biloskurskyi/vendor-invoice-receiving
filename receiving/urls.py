from django.urls import path

from receiving import views

urlpatterns = [
    path('', views.InvoiceListView.as_view(), name='invoice_list'),
    path('upload/', views.upload_invoice, name='upload_invoice'),
    path('invoices/<int:pk>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:pk>/approve/', views.approve, name='approve_invoice'),
    path('invoices/<int:pk>/reject/', views.reject, name='reject_invoice'),
    path('stock/', views.ProductListView.as_view(), name='product_list'),
    path('orders/', views.PurchaseOrderListView.as_view(), name='purchaseorder_list'),
]
