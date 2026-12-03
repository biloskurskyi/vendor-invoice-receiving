from django.contrib import messages
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.views.generic import ListView

from receiving.forms import InvoiceLineFormSet, UploadForm
from receiving.models import Invoice, InvoiceStatus, Product, PurchaseOrder
from receiving.services import (
    OPEN_INVOICE_STATUSES,
    approve_invoice,
    correct_invoice,
    issue_ids,
    reject_invoice,
    store_invoice,
)


class InvoiceListView(ListView):
    queryset = Invoice.objects.select_related('vendor').order_by('-created_at')

    def get_context_data(self, **kwargs):
        return super().get_context_data(upload_form=UploadForm(), **kwargs)


class ProductListView(ListView):
    model = Product


class PurchaseOrderListView(ListView):
    queryset = PurchaseOrder.objects.select_related('vendor').prefetch_related('lines__product').order_by('po_number')


@require_POST
def upload_invoice(request):
    form = UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        context = {'object_list': InvoiceListView.queryset.all(), 'upload_form': form}
        return render(request, 'receiving/invoice_list.html', context, status=400)
    invoice = store_invoice(form.cleaned_data['file'].name, form.cleaned_data['text'])
    return redirect('invoice_detail', pk=invoice.pk)


def invoice_detail(request, pk):
    invoice = get_object_or_404(Invoice.objects.select_related('vendor', 'purchase_order', 'decided_by'), pk=pk)
    lines = invoice.lines.select_related('product', 'po_line__purchase_order')
    formset = InvoiceLineFormSet(request.POST or None, queryset=lines)
    if request.method == 'POST' and formset.is_valid():
        decide(request, correct_invoice, invoice, formset)
        return redirect('invoice_detail', pk=pk)
    context = {
        'invoice': invoice,
        'formset': formset,
        'is_open': invoice.status in OPEN_INVOICE_STATUSES,
        'issues': invoice.issues.select_related('line'),
        'issue_ids': issue_ids(invoice),
        'charges': invoice.charges.all(),
    }
    return render(request, 'receiving/invoice_detail.html', context)


@require_POST
def approve(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if decide(request, approve_invoice, invoice, request.user, request.POST.get('issues', '')):
        if invoice.status == InvoiceStatus.RECEIVED:
            messages.success(request, 'The invoice is received into stock.')
        else:
            messages.warning(request, 'The issues changed since the page was opened. Look at them again.')
    return redirect('invoice_detail', pk=pk)


@require_POST
def reject(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if decide(request, reject_invoice, invoice, request.user):
        messages.success(request, 'The invoice is rejected.')
    return redirect('invoice_detail', pk=pk)


def decide(request, action, invoice, *arguments):
    try:
        action(invoice, *arguments)
    except ValidationError as error:
        messages.error(request, ' '.join(error.messages))
        return False
    return True
