from django.core.exceptions import PermissionDenied
from .scope import program_scope


class ProgramMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        code = 'morning' if request.path.startswith(('/morning/', '/admin/morning/')) else 'summer'
        request.program_code = code
        with program_scope(code):
            return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if request.program_code == 'morning':
            user = request.user
            if request.path.startswith('/admin/') and user.is_authenticated and not user.is_general_manager:
                raise PermissionDenied('إدارة الصباحية للمدير العام فقط.')
            if user.is_authenticated and not (user.is_general_manager or user.is_teacher or user.is_parent):
                raise PermissionDenied('الصباحية للمعلم وولي الأمر والمدير العام فقط.')
        if request.method == 'POST' and request.program_code == 'summer':
            from accounts.models import SiteSettings
            if not SiteSettings.get_settings().summer_enabled and request.resolver_match and request.resolver_match.namespace in ('students', 'halls', 'attendance', 'evaluations'):
                raise PermissionDenied('البرنامج الصيفي متوقف حالياً.')
