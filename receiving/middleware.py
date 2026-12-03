from django.http import HttpResponse

from receiving.forms import MAX_UPLOAD_BYTES

# Room for the multipart boundaries and the other form fields around the file.
MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 64 * 1024


def request_size_limit(get_response):
    def middleware(request):
        # Django never reads more of a body than CONTENT_LENGTH says: refused here, the body is not read at all.
        length = request.META.get('CONTENT_LENGTH', '')
        if length.isdigit() and int(length) > MAX_REQUEST_BYTES:
            return HttpResponse(
                f'The request is larger than {MAX_REQUEST_BYTES // 1024} KB.', status=413, content_type='text/plain'
            )
        return get_response(request)

    return middleware
