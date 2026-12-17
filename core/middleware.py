from django.conf import settings
from django.utils import translation


class AdminEnglishMiddleware:
    """لوحة الأدمن (/admin/) بالإنجليزية، وباقي الموقع بالعربية."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = 'en' if request.path.startswith('/admin/') else settings.LANGUAGE_CODE
        translation.activate(lang)
        request.LANGUAGE_CODE = lang
        response = self.get_response(request)
        response.headers.setdefault('Content-Language', lang)
        translation.activate(settings.LANGUAGE_CODE)
        return response
