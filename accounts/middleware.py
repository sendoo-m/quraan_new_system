from django.utils.deprecation import MiddlewareMixin


class RolePermissionContextMiddleware(MiddlewareMixin):
    def process_view(self, request, view_func, view_args, view_kwargs):
        from .role_permissions import endpoint_permission
        if request.user.is_authenticated:
            request.user._role_permission_context = endpoint_permission(request)
