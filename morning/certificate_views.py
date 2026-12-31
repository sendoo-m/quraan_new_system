"""Use the existing certificate screens for the morning program."""
from datetime import date

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from certificates.defaults import THEMES
from certificates.models import CertificateTemplate, CertificateWording, IssuedCertificate
from certificates.views import _render_certs, _wording_previews, WordingSaveView
from core.pagination import paginate
from students.models import Student
from .dashboard_views import director
from .models import MonthlyCertificateBatch, MorningCertificateTarget
from .services import write_gate


def get_template(pk):
    return get_object_or_404(CertificateTemplate.all_objects, pk=pk, program_id='morning')


@director
def home(request):
    templates = CertificateTemplate.all_objects.filter(program_id='morning').select_related(
        'monthlycertificatebatch', 'morning_monthly_design', 'morning_target__stage', 'morning_target__grade').annotate(n=Count('issued')).order_by('-updated_at', '-pk')
    for template in templates:
        template.morning_is_snapshot = hasattr(template, 'monthlycertificatebatch') or hasattr(template, 'morning_monthly_design')
        template.n = IssuedCertificate.all_objects.filter(program_id='morning').filter(
            Q(template=template) | Q(template__morning_monthly_design__source=template)).count()
    wordings = _wording_previews()
    summer_wordings = set(CertificateTemplate.all_objects.filter(program_id='summer', wording__isnull=False).values_list('wording_id', flat=True))
    for wording in wordings:
        wording.can_delete_morning = wording.pk not in summer_wordings
    return render(request, 'certificates/home.html', {
        'cert_namespace': 'morning:certificates', 'morning_mode': True,
        'certificate_name_hint': 'مثال: شهادة الصباحية الشهرية',
        'templates_total': templates.count(), 'templates': paginate(request, templates), 'themes': THEMES,
        'issued_total': IssuedCertificate.all_objects.filter(program_id='morning').count(),
        'students_total': Student.all_objects.filter(program_id='morning', status='active').count(),
        'wordings': wordings,
    })


@director
def create(request):
    if request.method != 'POST':
        return home(request)
    key = request.POST.get('theme') or 'gold'
    if key not in THEMES:
        key = 'gold'
    theme = dict(THEMES[key])
    theme.pop('label', None)
    with transaction.atomic():
        write_gate()
        wording = CertificateWording.objects.first()
        template = CertificateTemplate.all_objects.create(program_id='morning',
            name=(request.POST.get('name') or f'شهادة الصباحية {date.today().year}')[:120],
            orientation='portrait' if request.POST.get('orientation') == 'portrait' else 'landscape',
            theme=key, created_by=request.user, wording=wording,
            before_name=wording.before_name if wording else '', after_name=wording.after_name if wording else '',
            signatures=[{'title': 'مدير المقرأة', 'name': ''}, {'title': 'المعلم', 'name': ''}], **theme)
    return redirect('morning:template_design', pk=template.pk)


@director
@require_POST
def duplicate(request, pk):
    with transaction.atomic():
        write_gate()
        template = get_template(pk)
        target = getattr(template, 'morning_target', None)
        template.pk = None
        template.name = f'{template.name} (نسخة)'[:120]
        template.is_published = False
        template.created_by = request.user
        template.min_age, template.max_age = None, None
        template.save()
        if target:
            MorningCertificateTarget.objects.create(template=template, stage=target.stage, grade=target.grade)
    messages.success(request, 'تم نسخ التصميم إلى مسودة جديدة؛ الشهادات السابقة لم تتغير.')
    return redirect('morning:template_design', pk=template.pk)


@director
@require_POST
def delete(request, pk):
    with transaction.atomic():
        write_gate()
        template = get_template(pk)
        if (MonthlyCertificateBatch.objects.filter(template=template).exists()
            or hasattr(template, 'morning_monthly_design') or template.morning_runs.exists()
            or IssuedCertificate.all_objects.filter(template=template).exists()):
            raise PermissionDenied('التصميم مرتبط بشهادات صادرة؛ يحتفظ النظام به لحماية السجلات.')
        template.delete()
    messages.success(request, 'تم حذف مسودة التصميم غير المستخدمة.')
    return redirect('morning:certificates:home')


@director
@require_POST
def publish(request, pk):
    with transaction.atomic():
        write_gate()
        template = get_template(pk)
        template.is_published = request.POST.get('publish') == '1'
        template.save(update_fields=['is_published', 'updated_at'])
        CertificateTemplate.all_objects.filter(program_id='morning',
            morning_monthly_design__source=template).update(is_published=template.is_published)
    messages.success(request, 'تم تحديث ظهور الشهادات لأولياء الأمور.')
    if template.is_published and not IssuedCertificate.all_objects.filter(program_id='morning').filter(
            Q(template=template) | Q(template__morning_monthly_design__source=template)).exists():
        messages.warning(request, 'هذا تصميم فقط ولم تصدر منه شهادات بعد. افتح «إصدار» وحدد الشهر ثم أصدر شهادات الطلاب.')
    return redirect('morning:certificates:home')


@director
def print_all(request, pk):
    template = get_template(pk)
    certs = IssuedCertificate.all_objects.filter(program_id='morning').filter(
        Q(template=template) | Q(template__morning_monthly_design__source=template)).select_related('template', 'student').order_by('hall_name', 'student_name')
    if request.GET.get('month'):
        from .certificate_forms import MonthField
        from django.core.exceptions import ValidationError
        try:
            certs = certs.filter(monthlyaward__batch__month=MonthField().clean(request.GET['month']))
        except ValidationError:
            certs = certs.none()
    return _render_certs(request, certs, template.name, back=reverse('morning:certificates:home'))


@director
@require_POST
def wording_add(request):
    return WordingSaveView.as_view()(request)


@director
@require_POST
def wording_delete(request, pk):
    with transaction.atomic():
        write_gate()
        wording = get_object_or_404(CertificateWording, pk=pk, is_builtin=False)
        if CertificateTemplate.all_objects.filter(program_id='summer', wording=wording).exists():
            raise PermissionDenied('الصيغة مستخدمة في الصيفية؛ يمكن إنشاء صيغة أخرى للصباحية.')
        wording.delete()
    messages.success(request, 'تم حذف الصيغة غير المستخدمة في الصيفية.')
    return redirect('morning:certificates:home')


@login_required
def mine(request):
    user = request.user
    if not (user.is_parent or user.is_general_manager):
        raise PermissionDenied
    qs = IssuedCertificate.all_objects.filter(program_id='morning', template__is_published=True).select_related('template', 'student')
    if user.is_parent:
        qs = qs.filter(student__parent=user)
    return render(request, 'certificates/mine.html', {'certs': paginate(request, qs.order_by('-issued_on', 'student_name')),
        'cert_view_name': 'morning:certificates:view'})
