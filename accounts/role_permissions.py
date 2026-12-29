"""Additive role permissions; existing role and object access rules stay intact."""
from .models import RolePermission


def has_extra_permission(user, resource, action=None):
    if not user.is_authenticated or not user.is_active:
        return False
    if action is None:
        context = getattr(user, '_role_permission_context', None)
        action = context[1] if context and context[0] == resource else 'view'
    if user.is_general_manager or user.is_superuser:
        return True
    if resource in ('students', 'halls', 'attendance', 'evaluations') and getattr(user, f'can_manage_{resource}', False):
        return True
    if not hasattr(user, '_extra_role_permissions'):
        user._extra_role_permissions = set(RolePermission.objects.filter(role=user.role).values_list('resource', 'action'))
    permissions = user._extra_role_permissions
    if action == 'view':
        return any(section == resource for section, _ in permissions)
    return (resource, action) in permissions


def endpoint_permission(request):
    match = request.resolver_match
    if not match or match.namespace not in ('students', 'halls', 'attendance', 'evaluations', 'certificates'):
        return None
    resource, name = match.namespace, match.url_name
    if resource == 'students' and name == 'bulk_action':
        action = request.POST.get('action')
        if action in ('auto_assign', 'activate', 'deactivate'):
            return resource, 'change'
        if action in ('remove', 'delete'):
            return resource, 'delete'
        return None
    read_names = {
        'students': {'list', 'detail', 'duplicates', 'quick_search'},
        'halls': {'list', 'detail', 'all_schedules', 'subjects', 'templates', 'template_detail', 'unified', 'unified_detail', 'export_excel'},
        'attendance': {'students', 'staff', 'report', 'staff_report', 'student_summary', 'students_summary', 'daily_attendance'},
        'evaluations': {'hall_followups', 'all_followups', 'evaluate_hall_select'},
        'certificates': {'home', 'view', 'mine', 'print_all'},
    }
    if name in read_names[resource] and request.method in ('GET', 'HEAD', 'OPTIONS'):
        return resource, 'view'
    if resource == 'attendance' and name in ('take', 'staff_mark'):
        return resource, 'view' if request.method in ('GET', 'HEAD') else 'change'
    if name in ('create', 'register', 'subject_create', 'template_create', 'template_entry_add',
                'unified_create', 'add_followup', 'wording_add', 'duplicate'):
        return resource, 'add'
    if name in ('delete', 'remove', 'subject_delete', 'template_delete', 'template_entry_delete', 'wording_delete'):
        return resource, 'delete'
    if name in ('update', 'assign_hall', 'bulk_assign', 'transfer', 'manual_assign', 'restore',
                'subject_update', 'template_update', 'template_assign_halls', 'unified_grid', 'unified_halls',
                'unified_settings', 'unified_from_hall', 'edit_followup', 'evaluate', 'evaluate_hall',
                'design', 'publish', 'issue', 'distribute'):
        return resource, 'change'
    if resource == 'halls' and name == 'schedule':
        return resource, 'view' if request.method in ('GET', 'HEAD') else 'change'
    return None


def request_has_extra_permission(request):
    permission = endpoint_permission(request)
    return bool(permission and has_extra_permission(request.user, *permission))
