from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.views import View

from .models import RolePermission, User
from .permissions import GeneralManagerRequiredMixin


class RolePermissionsView(GeneralManagerRequiredMixin, View):
    def get(self, request):
        selected = set(RolePermission.objects.values_list('role', 'resource', 'action'))
        roles = []
        for role, label in User.ROLES:
            if role == User.ROLE_GENERAL_MANAGER:
                continue
            resources = []
            for resource, title in RolePermission.RESOURCES:
                resources.append({'label': title, 'cells': [
                    {'value': f'{role}:{resource}:{action}', 'selected': (role, resource, action) in selected,
                     'enabled': action in RolePermission.SUPPORTED_ACTIONS[resource], 'label': action_label}
                    for action, action_label in RolePermission.ACTIONS]})
            roles.append({'label': label, 'resources': resources})
        return render(request, 'settings/role_permissions.html', {'roles': roles, 'actions': RolePermission.ACTIONS})

    @transaction.atomic
    def post(self, request):
        allowed = {(role, resource, action) for role, _ in User.ROLES
                   if role != User.ROLE_GENERAL_MANAGER
                   for resource, _ in RolePermission.RESOURCES for action, _ in RolePermission.ACTIONS
                   if action in RolePermission.SUPPORTED_ACTIONS[resource]}
        values = {tuple(value.split(':')) for value in request.POST.getlist('grants')}
        if not values <= allowed:
            messages.error(request, 'توجد صلاحيات غير صالحة؛ لم يُحفظ أي تغيير.')
            return redirect('settings:role_permissions')
        RolePermission.objects.exclude(role=User.ROLE_GENERAL_MANAGER).delete()
        RolePermission.objects.bulk_create([
            RolePermission(role=role, resource=resource, action=action) for role, resource, action in values])
        messages.success(request, 'تم تطبيق الإضافات على جميع مستخدمي الأدوار مع الاحتفاظ بصلاحياتهم الحالية.')
        return redirect('settings:role_permissions')
