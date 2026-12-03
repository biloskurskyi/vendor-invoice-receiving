from rest_framework import generics, status
from rest_framework.response import Response

from receiving.forms import UploadForm
from receiving.models import Invoice
from receiving.serializers import InvoiceSerializer
from receiving.services import store_invoice

INVOICES = (
    Invoice.objects.select_related('vendor', 'purchase_order')
    .prefetch_related('lines__product', 'charges', 'issues__line')
    .order_by('-created_at')
)


class InvoiceListCreateView(generics.ListAPIView):
    queryset = INVOICES
    serializer_class = InvoiceSerializer

    def post(self, request):
        form = UploadForm(request.data, request.FILES)
        if not form.is_valid():
            return Response(form.errors.get_json_data(), status=status.HTTP_400_BAD_REQUEST)
        invoice = store_invoice(form.cleaned_data['file'].name, form.cleaned_data['text'])
        return Response(InvoiceSerializer(INVOICES.get(pk=invoice.pk)).data, status=status.HTTP_201_CREATED)


class InvoiceDetailView(generics.RetrieveAPIView):
    queryset = INVOICES
    serializer_class = InvoiceSerializer
