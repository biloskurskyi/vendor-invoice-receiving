from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator

from receiving.models import InvoiceLine

MAX_UPLOAD_BYTES = 1024 * 1024


class UploadForm(forms.Form):
    file = forms.FileField(validators=[FileExtensionValidator(['json', 'csv'])])

    def clean_file(self):
        upload = self.cleaned_data['file']
        if upload.size > MAX_UPLOAD_BYTES:
            raise ValidationError(f'The file is larger than {MAX_UPLOAD_BYTES // 1024} KB.')
        try:
            # utf-8-sig drops the byte order mark that Excel puts in front of a saved CSV.
            text = upload.read().decode('utf-8-sig')
        except UnicodeDecodeError as error:
            raise ValidationError('The file is not UTF-8 text.') from error
        if '\x00' in text:
            raise ValidationError('The file contains a null byte and is not a text invoice.')
        self.cleaned_data['text'] = text
        return upload


InvoiceLineFormSet = forms.modelformset_factory(
    InvoiceLine, fields=['confirmed_product', 'quantity'], extra=0, edit_only=True
)
