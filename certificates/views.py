"""
الشهادات: مصمم التصميم (معاينة حية + سحب العناصر)، الصيغ، الإصدار للطلاب، العرض والطباعة،
وصفحة عامة لأولياء الأمور للبحث برقم الهاتف أو اسم الطالب، والتحقق برمز QR.
"""
import json
from datetime import date

from core.pagination import paginate
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.db import transaction
from django.db.models import Count, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views import View

from accounts.role_permissions import has_extra_permission
from accounts.models import SiteSettings, User
from accounts.permissions import GeneralSupervisorRequiredMixin, user_can_access_student
from accounts.utils import normalize_ar_name, normalize_phone
from halls.models import Hall
from students.models import Student
from .defaults import (ELEMENTS, FONTS, FONTS_URL, FRAMES, PLACEHOLDERS, SIG_ROWS, TEXT_KEYS, THEMES,
                       default_layout)
from .models import CertificateTemplate, CertificateWording, IssuedCertificate
from .auto import pick_template, stats_text, sync_all, sync_children
from .text import count_ar, arabic_date, cert_data, fill, guess_gender, memorization_text


# ───────────────────────── أدوات ─────────────────────────

class _Preview:
    """شهادة وهمية للمعاينة في المصمم (لا تُحفظ)"""
    serial = 1
    code = 'PREVIEW'

    def __init__(self, name, mem, hall, gender):
        self.student_name, self.memorization_text, self.hall_name, self.gender = name, mem, hall, gender
        self.issued_on = date.today()


def _site_logo_url():
    s = SiteSettings.get_settings()
    logo = getattr(s, 'logo', None)
    return logo.url if logo else ''


def page_context(request, t, cert, design=False):
    """سياق قالب الصفحة _page.html"""
    data = cert_data(cert)
    g = cert.gender
    verify = ''
    if getattr(cert, 'pk', None):
        verify = request.build_absolute_uri(reverse('certificates:public_view', args=[cert.code]))
    c = {
        'top': t.top_text,
        'title': fill(t.title_text, data, g),
        'intro': fill(t.before_name, data, g),
        'name': cert.student_name,
        'body': fill(t.after_name, data, g),
        'date': f'{t.date_prefix} {data["التاريخ"]}'.strip(),
        'serial': cert.serial, 'code': cert.code, 'verify_url': verify or request.build_absolute_uri('/'),
    }
    sigs = t.signature_list()
    L = t.current_layout
    for i in range(1, 5):  # ظهور التوقيعات يتبع عددها
        L[f'sig{i}']['show'] = i <= len(sigs)
    if design:  # المصمم يحتاج الخانات الأربع ليُظهرها ويخفيها مباشرة
        sigs += [{'key': f'sig{i}', 'title': 'التوقيع', 'name': '', 'image': ''} for i in range(len(sigs) + 1, 5)]
    return {
        't': t, 'L': L, 'c': c, 'sigs': sigs, 'text_keys': TEXT_KEYS,
        'logo1': t.logo1.url if t.logo1 else _site_logo_url(),  # افتراضياً: شعار المقرأة من الإعدادات
        'logo2': t.logo2.url if t.logo2 else '',
    }


def _can_see(user, cert):
    if cert.program_id == 'morning' and user.is_authenticated:
        return user.is_general_manager or (user.is_parent and cert.student.parent_id == user.pk and cert.template.is_published)
    if not user.is_authenticated:
        return cert.template.is_published
    if has_extra_permission(user, 'certificates', 'view'):
        return True
    if user.is_general_manager or user.is_general_supervisor:
        return True
    if user.is_parent:
        return cert.student.parent_id == user.pk and cert.template.is_published
    return user_can_access_student(user, cert.student, resource='certificates')


def _eligible_students():
    return (Student.objects.exclude(status__in=[Student.STATUS_WITHDRAWN, Student.STATUS_REJECTED])
            .select_related('hall', 'parent').order_by('hall__name', 'first_name', 'last_name'))


# ───────────────────────── لوحة الشهادات ─────────────────────────

class CertificateHomeView(GeneralSupervisorRequiredMixin, View):
    def get(self, request):
        done = stats_text(sync_all(by=request.user)) if request.user.is_general_manager or request.user.is_general_supervisor else ''
        if done:
            messages.info(request, 'تحديث تلقائي حسب السن: ' + done + '.')
        templates = CertificateTemplate.objects.annotate(n=Count('issued')).order_by('-updated_at')
        return render(request, 'certificates/home.html', {
            'templates': paginate(request, templates), 'themes': THEMES,
            'issued_total': IssuedCertificate.objects.count(),
            'students_total': _eligible_students().count(),
            'wordings': _wording_previews(),
        })


def _wording_previews():
    """الصيغ معبأة ببيانات مثال (بدلاً من عرض الرموز الخام)"""
    d = cert_data(_Preview('', 'جزء عمّ', 'قاعة النور', 'm'))
    out = []
    for w in CertificateWording.objects.all():
        w.preview_before = fill(w.before_name, d, 'm')
        w.preview_after = fill(w.after_name, d, 'm')
        out.append(w)
    return out


class TemplateCreateView(GeneralSupervisorRequiredMixin, View):
    def post(self, request):
        theme_key = request.POST.get('theme') or 'gold'
        theme = dict(THEMES.get(theme_key, THEMES['gold']))
        theme.pop('label', None)
        wording = CertificateWording.objects.first()
        t = CertificateTemplate.objects.create(
            name=request.POST.get('name') or f'شهادة {date.today().year}',
            orientation=request.POST.get('orientation') if request.POST.get('orientation') in ('portrait', 'landscape') else 'landscape',
            theme=theme_key, created_by=request.user, wording=wording,
            before_name=wording.before_name if wording else '', after_name=wording.after_name if wording else '',
            signatures=[{'title': 'مدير المقرأة', 'name': ''}, {'title': 'المشرف العام', 'name': ''}],
            **theme,
        )
        return redirect('certificates:design', t.pk)


class TemplateDuplicateView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        t.pk = None
        t.name = f'{t.name} (نسخة)'
        t.is_published = False
        t.created_by = request.user
        had_rules = t.has_rules()
        t.target_gender, t.min_age, t.max_age = '', None, None   # النسخة بلا قاعدة حتى لا تسحب طلاب الأصل
        t.save()
        messages.success(request, 'تم نسخ التصميم — الصور مشتركة مع الأصل.'
                         + (' حدّد للنسخة «لمن هذا النموذج؟» (السن/النوع) لتُوزَّع تلقائيًا.' if had_rules else ''))
        return redirect('certificates:design', t.pk)


class TemplateDeleteView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        n = t.issued.count()
        had_rules = t.has_rules()
        t.delete()
        if had_rules:
            sync_all(by=request.user)
        messages.success(request, f'تم حذف التصميم «{t.name}»' + (' و' + count_ar(n, 'شهادة', 'شهادتين', 'شهادات', 'شهادة') + ' صادرة منه.' if n else '.'))
        return redirect('certificates:home')


class TemplatePublishView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        t.is_published = request.POST.get('publish') == '1'
        t.save(update_fields=['is_published', 'updated_at'])
        messages.success(request, 'الشهادات الآن ظاهرة لأولياء الأمور ✅' if t.is_published
                         else 'تم إخفاء الشهادات عن أولياء الأمور.')
        return redirect(request.POST.get('next') or 'certificates:home')


# ───────────────────────── المصمم ─────────────────────────

def _preview_students():
    out = []
    for s in _eligible_students().filter(status=Student.STATUS_ACTIVE)[:25]:
        out.append({'id': s.pk, 'name': s.get_full_name(), 'mem': memorization_text(s),
                    'hall': s.hall.name if s.hall else '', 'gender': s.gender or guess_gender(s.first_name)})
    if not out:
        out.append({'id': 0, 'name': 'عبد الرحمن محمد أحمد', 'mem': 'جزء عمّ وجزء تبارك', 'hall': 'قاعة النور', 'gender': 'm'})
    out.append({'id': -1, 'name': 'مريم أحمد محمود', 'mem': 'جزء عمّ', 'hall': 'قاعة الفردوس', 'gender': 'f'})
    return out


class DesignerView(GeneralSupervisorRequiredMixin, View):
    IMAGE_FIELDS = ['background_image', 'logo1', 'logo2', 'sig_image_1', 'sig_image_2', 'sig_image_3', 'sig_image_4']

    def get(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        samples = _preview_students()
        s = samples[0]
        preview = _Preview(s['name'], s['mem'], s['hall'], s['gender'])
        layouts = default_layout()
        for o in ('portrait', 'landscape'):
            for k, v in (t.layout or {}).get(o, {}).items():
                if k in layouts[o] and isinstance(v, dict):
                    layouts[o][k].update(v)
        site = SiteSettings.get_settings()
        ctx = page_context(request, t, preview, design=True)
        ctx.update({
            'elements': ELEMENTS, 'fonts': FONTS, 'frames': FRAMES, 'themes': THEMES,
            'themes_json': json.dumps(THEMES, ensure_ascii=False),
            'placeholders': PLACEHOLDERS, 'fonts_url': FONTS_URL,
            'wordings': CertificateWording.objects.all(),
            'wordings_json': json.dumps({w.pk: {'title': w.title, 'before': w.before_name, 'after': w.after_name}
                                         for w in CertificateWording.objects.all()}, ensure_ascii=False),
            'layouts_json': json.dumps(layouts), 'sig_rows_json': json.dumps(SIG_ROWS), 'defaults_json': json.dumps(default_layout()),
            'samples_json': json.dumps(samples, ensure_ascii=False), 'samples': samples,
            'site_name': site.name, 'today_ar': arabic_date(date.today()),
            'data_json': json.dumps(cert_data(preview), ensure_ascii=False),
            'sig_count': len(t.signature_list()),
            'sig_rows': [(i, (t.signatures or [])[i - 1] if i <= len(t.signatures or []) else {}, t.sig_images()[i - 1])
                         for i in range(1, 5)],
            'design': True,
        })
        ctx.update(getattr(request, 'morning_design_context', {}))
        return render(request, 'certificates/designer.html', ctx)

    def post(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        P = request.POST
        t.name = (P.get('name') or t.name)[:120]
        if P.get('orientation') in ('portrait', 'landscape'):
            t.orientation = P['orientation']
        t.theme = P.get('theme', t.theme)[:20]
        for f in ('bg_color', 'accent_color', 'text_color', 'name_color'):
            v = P.get(f, '')
            if v.startswith('#') and len(v) in (4, 7, 9):
                setattr(t, f, v)
        if P.get('frame') in dict(FRAMES):
            t.frame = P['frame']
        for f in ('font_title', 'font_body'):
            if P.get(f) in dict(FONTS):
                setattr(t, f, P[f])
        t.use_background = P.get('use_background') == 'on'
        try:
            t.background_opacity = max(5, min(100, int(P.get('background_opacity', 100))))
        except ValueError:
            pass
        t.top_text = P.get('top_text', '')[:200]
        t.title_text = P.get('title_text', '')[:100] or 'شهادة تقدير'
        t.before_name = P.get('before_name', '')
        t.after_name = P.get('after_name', '')
        t.date_prefix = P.get('date_prefix', '')[:60]
        had_rules = t.has_rules()
        t.target_gender = P.get('target_gender') if P.get('target_gender') in ('m', 'f') else ''
        for f in ('min_age', 'max_age'):
            v = (P.get(f) or '').strip()
            setattr(t, f, int(v) if v.isdigit() and int(v) <= 99 else None)
        if t.min_age is not None and t.max_age is not None and t.min_age > t.max_age:
            t.min_age, t.max_age = t.max_age, t.min_age
        w = P.get('wording')
        t.wording = CertificateWording.objects.filter(pk=w).first() if w and w.isdigit() else None

        try:
            count = max(0, min(4, int(P.get('sig_count', 0))))
        except ValueError:
            count = 0
        t.signatures = [{'title': P.get(f'sig_title_{i}', '')[:80], 'name': P.get(f'sig_name_{i}', '')[:80]}
                        for i in range(1, count + 1)]

        try:
            incoming = json.loads(P.get('layout') or '{}')
        except ValueError:
            incoming = {}
        layout = default_layout()
        for o in ('portrait', 'landscape'):
            for k, v in (incoming.get(o) or {}).items():
                if k in layout[o] and isinstance(v, dict):
                    for prop in ('x', 'y', 'w', 'size'):
                        if isinstance(v.get(prop), (int, float)):
                            layout[o][k][prop] = round(max(0, min(200, v[prop])), 2)
                    if v.get('align') in ('right', 'center', 'left', 'justify'):
                        layout[o][k]['align'] = v['align']
                    if isinstance(v.get('show'), bool):
                        layout[o][k]['show'] = v['show']
            for i in range(1, 5):  # عدد التوقيعات يحدد ظهورها
                layout[o][f'sig{i}']['show'] = i <= count
        t.layout = layout

        for f in self.IMAGE_FIELDS:
            if P.get(f'clear_{f}') == '1':
                getattr(t, f).delete(save=False) if getattr(t, f) and not _shared(t, f) else None
                setattr(t, f, '')
            elif request.FILES.get(f):
                setattr(t, f, request.FILES[f])
        t.save()
        if t.program_id == 'morning':
            messages.success(request, 'تم حفظ التصميم الصباحي.')
            if P.get('then') == 'issue':
                return redirect('morning:certificates:issue', template_pk=t.pk)
            return redirect('morning:template_design', pk=t.pk)
        done = stats_text(sync_all(by=request.user)) if t.has_rules() or had_rules else ''
        messages.success(request, 'تم حفظ التصميم ✅' + (' — ' + done if done else ''))
        if P.get('then') == 'issue':
            return redirect('certificates:issue', t.pk)
        return redirect('certificates:design', t.pk)


def _shared(t, field):
    """هل الصورة مستخدمة في تصميم آخر (بعد النسخ)؟ — لا نحذف الملف حينها"""
    name = getattr(t, field).name
    return any(CertificateTemplate.objects.exclude(pk=t.pk).filter(**{f: name}).exists()
               for f in DesignerView.IMAGE_FIELDS)


class WordingSaveView(GeneralSupervisorRequiredMixin, View):
    """إضافة صيغة جديدة (AJAX)"""

    def post(self, request):
        title = (request.POST.get('title') or '').strip()[:100]
        before = (request.POST.get('before') or '').strip()
        after = (request.POST.get('after') or '').strip()
        if not title or not (before or after):
            return JsonResponse({'ok': False, 'error': 'اكتب اسم الصيغة ونصها'}, status=400)
        w = CertificateWording.objects.create(title=title, before_name=before, after_name=after,
                                              created_by=request.user)
        return JsonResponse({'ok': True, 'id': w.pk, 'title': w.title, 'before': before, 'after': after})


class WordingDeleteView(GeneralSupervisorRequiredMixin, View):
    def post(self, request, pk):
        w = get_object_or_404(CertificateWording, pk=pk, is_builtin=False)
        w.delete()
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({'ok': True})
        messages.success(request, 'تم حذف الصيغة.')
        return redirect('certificates:home')


# ───────────────────────── الإصدار ─────────────────────────

class IssueView(GeneralSupervisorRequiredMixin, View):
    def _students(self, request):
        qs = _eligible_students()
        hall = request.GET.get('hall') or request.POST.get('hall_filter')
        if hall == 'none':
            qs = qs.filter(hall__isnull=True)
        elif hall and hall.isdigit():
            qs = qs.filter(hall_id=hall)
        if (request.GET.get('status') or request.POST.get('status_filter')) != 'all':
            qs = qs.filter(status=Student.STATUS_ACTIVE)
        return qs, hall

    @staticmethod
    def _only_fitting(t, qs):
        """نموذج له قاعدة: لا يظهر/يُصدر إلا لمن يناسبه فعلاً (ويأخذه تلقائيًا)"""
        if not t.has_rules():
            return qs
        from .auto import rule_templates
        rts = rule_templates()
        return qs.filter(pk__in=[s.pk for s in qs if pick_template(rts, s)[0] == t])

    def get(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        if t.has_rules():
            sync_all(by=request.user)
        qs, hall = self._students(request)
        qs = self._only_fitting(t, qs)
        issued = {c.student_id: c for c in t.issued.all()}
        rows = []
        for s in qs.prefetch_related('memorized_surahs'):
            c = issued.get(s.pk)
            rows.append({'s': s, 'cert': c,
                         'mem': c.memorization_text if c else memorization_text(s),
                         'gender': c.gender if c else (s.gender or guess_gender(s.first_name)),
                         'fits': t.matches(s.gender or guess_gender(s.first_name), s.calculate_age(date.today()))})
        return render(request, 'certificates/issue.html', {
            't': t, 'rows': rows, 'halls': Hall.objects.order_by('name'), 'hall': hall,
            'status': request.GET.get('status', ''), 'issued_count': len(issued),
        })

    @transaction.atomic
    def post(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        P = request.POST
        if P.get('action') == 'revoke':
            ids = [int(i) for i in P.getlist('ids') if i.isdigit()]
            n, _ = t.issued.filter(student_id__in=ids).delete()
            messages.success(request, 'تم إلغاء ' + count_ar(n, 'شهادة', 'شهادتين', 'شهادات', 'شهادة') + '.')
            return redirect(request.get_full_path())
        if P.get('action') == 'all':
            qs, _ = self._students(request)
            ids = list(qs.values_list('pk', flat=True))
        else:
            ids = [int(i) for i in P.getlist('ids') if i.isdigit()]
        students = self._only_fitting(t, Student.objects.filter(pk__in=ids)).select_related('hall')
        created = updated = 0
        for s in students:
            mem = (P.get(f'mem_{s.pk}') or '').strip()[:300] or memorization_text(s)
            gender = P.get(f'gender_{s.pk}') if P.get(f'gender_{s.pk}') in ('m', 'f') else (s.gender or guess_gender(s.first_name))
            c, is_new = IssuedCertificate.objects.get_or_create(
                template=t, student=s,
                defaults={'student_name': s.get_full_name(), 'gender': gender, 'memorization_text': mem,
                          'hall_name': s.hall.name if s.hall else '', 'issued_by': request.user})
            if is_new:
                created += 1
            else:
                c.student_name, c.gender, c.memorization_text = s.get_full_name(), gender, mem
                c.hall_name = s.hall.name if s.hall else c.hall_name
                c.save()
                updated += 1
        if P.get('publish') == '1' and not t.is_published:
            t.is_published = True
            t.save(update_fields=['is_published', 'updated_at'])
        parts = []
        if created:
            parts.append('إصدار ' + count_ar(created, 'شهادة جديدة', 'شهادتين جديدتين', 'شهادات جديدة', 'شهادة جديدة'))
        if updated:
            parts.append('تحديث ' + count_ar(updated, 'شهادة', 'شهادتين', 'شهادات', 'شهادة'))
        if parts:
            messages.success(request, 'تم ' + ' و'.join(parts) + ' ✅')
        else:
            messages.warning(request, 'لم تحدد أي طالب.')
        return redirect(request.get_full_path())


# ───────────────────────── العرض والطباعة ─────────────────────────

def _render_certs(request, certs, title, back=None, public=False, verified=False):
    pages = [page_context(request, c.template, c) for c in certs]
    orientation = pages[0]['t'].orientation if pages else 'landscape'
    return render(request, 'certificates/view.html', {
        'pages': pages, 'certs': certs, 'title': title, 'back': back, 'public': public,
        'verified': verified, 'orientation': orientation, 'fonts_url': FONTS_URL,
        'site': SiteSettings.get_settings(),
    })


class CertificateView(LoginRequiredMixin, View):
    def get(self, request, pk):
        c = get_object_or_404(IssuedCertificate.objects.select_related('template', 'student'), pk=pk)
        if not _can_see(request.user, c):
            raise Http404
        back = reverse('certificates:issue', args=[c.template_id]) if request.user.is_staff_member \
            else reverse('certificates:mine')
        return _render_certs(request, [c], c.student_name, back=back)


class PrintAllView(GeneralSupervisorRequiredMixin, View):
    def get(self, request, pk):
        t = get_object_or_404(CertificateTemplate, pk=pk)
        qs = t.issued.select_related('template', 'student').order_by('hall_name', 'student_name')
        hall = request.GET.get('hall')
        if hall:
            qs = qs.filter(student__hall_id=hall) if hall.isdigit() else qs
        ids = request.GET.get('ids')
        if ids:
            qs = qs.filter(student_id__in=[int(i) for i in ids.split(',') if i.isdigit()])
        certs = list(qs)
        if not certs:
            messages.warning(request, 'لا توجد شهادات صادرة للطباعة — أصدرها أولاً.')
            return redirect('certificates:issue', t.pk)
        return _render_certs(request, certs, f'{t.name} — {len(certs)} شهادة',
                             back=reverse('certificates:issue', args=[t.pk]))


class MyCertificatesView(LoginRequiredMixin, View):
    """شهادات أبناء ولي الأمر"""

    def get(self, request):
        if request.user.is_parent:
            sync_children(request.user)
        certs = (IssuedCertificate.objects.filter(student__parent=request.user, template__is_published=True)
                 .select_related('template', 'student').order_by('-issued_on'))
        return render(request, 'certificates/mine.html', {'certs': paginate(request, certs)})


# ───────────────────────── الصفحات العامة ─────────────────────────

class PublicFindView(View):
    """بحث ولي الأمر عن شهادة ابنه برقم الهاتف أو الاسم الكامل للطالب"""

    program_code = None

    def get(self, request):
        q = (request.GET.get('q') or '').strip()[:100]
        results, searched, error = [], bool(q), ''
        from .search import matches_name, matches_phone, name_words
        selected_program = request.GET.get('program', self.program_code or 'all')
        if selected_program not in ('all', 'morning', 'summer'):
            selected_program = self.program_code or 'all'
        scope = IssuedCertificate.all_objects.select_related('template', 'student__parent')
        if selected_program != 'all':
            scope = scope.filter(program_id=selected_program)
        if q:
            published = scope.filter(template__is_published=True)
            phone = normalize_phone(q)
            numeric_query = not any(c.isalpha() for c in q)
            if numeric_query and phone and len(phone) >= 8 and phone.lstrip('+').isdigit():
                results = [c for c in published if matches_phone(q, c.student)]
            elif len(name_words(q)) < 2:
                error = 'اكتب كلمتين على الأقل من اسم الطالب، أو رقم الهاتف المسجل.'
            else:
                results = [c for c in published if matches_name(q, c.student_name, c.student.get_full_name())]
        diagnostics = None
        if request.user.is_authenticated and request.user.is_general_manager:
            diagnostics = {'issued': scope.count(), 'published': scope.filter(template__is_published=True).count(),
                'hidden': scope.filter(template__is_published=False).count()}
        return render(request, 'certificates/find.html', {
            'q': q, 'results': results, 'searched': searched, 'error': error,
            'site': SiteSettings.get_settings(), 'selected_program': selected_program,
            'diagnostics': diagnostics,
        })


class PublicCertificateView(View):
    """عرض الشهادة برمزها — هو نفسه رابط التحقق في رمز QR"""

    def get(self, request, code):
        c = get_object_or_404(IssuedCertificate.all_objects.select_related('template', 'student'), code=code)
        staff = request.user.is_authenticated and request.user.is_staff_member
        if c.program_id == 'morning':
            staff = request.user.is_authenticated and request.user.is_general_manager
        if not c.template.is_published and not staff:
            raise Http404
        return _render_certs(request, [c], c.student_name, back=reverse('certificates:find'), public=True, verified=True)


# ───────────────────────── التوزيع التلقائي على أكثر من نموذج ─────────────────────────

class DistributeView(GeneralSupervisorRequiredMixin, View):
    """يوزّع النماذج على الطلاب تلقائياً: كل طالب يأخذ النموذج المناسب لسنه ونوعه"""

    def _setup(self, request):
        src = request.POST if request.method == 'POST' else request.GET
        all_templates = list(CertificateTemplate.objects.order_by('-updated_at'))
        if 'use' in src or src.get('chosen'):
            ids = {int(i) for i in src.getlist('use') if i.isdigit()}
        else:  # افتراضياً: كل النماذج
            ids = {t.pk for t in all_templates}
        chosen = [t for t in all_templates if t.pk in ids]
        qs = _eligible_students()
        hall = src.get('hall') or ''
        if hall.isdigit():
            qs = qs.filter(hall_id=hall)
        return all_templates, chosen, qs, hall

    def get(self, request):
        all_templates, chosen, qs, hall = self._setup(request)
        rows, counts, missing = [], {t.pk: 0 for t in chosen}, 0
        current = {}
        for c in IssuedCertificate.objects.filter(template__in=chosen).values('student_id', 'template_id'):
            current.setdefault(c['student_id'], set()).add(c['template_id'])
        for s in qs:
            t, age = pick_template(chosen, s)
            if t:
                counts[t.pk] += 1
            else:
                missing += 1
            rows.append({'s': s, 't': t, 'age': age, 'done': t is not None and t.pk in current.get(s.pk, ())})
        return render(request, 'certificates/distribute.html', {
            'all_templates': all_templates, 'chosen_ids': {t.pk for t in chosen},
            'chosen': [(t, counts[t.pk]) for t in chosen], 'rows': rows, 'missing': missing,
            'halls': Hall.objects.order_by('name'), 'hall': hall,
        })

    @transaction.atomic
    def post(self, request):
        _, chosen, qs, hall = self._setup(request)
        if not chosen:
            messages.warning(request, 'اختر نموذجاً واحداً على الأقل.')
            return redirect('certificates:distribute')
        created = moved = 0
        chosen_ids = [t.pk for t in chosen]
        for s in qs.prefetch_related('memorized_surahs'):
            t, _ = pick_template(chosen, s)
            if not t:
                continue
            # طالب واحد = شهادة واحدة من بين النماذج المختارة (ينتقل للنموذج الأنسب إن تغيّر)
            old = IssuedCertificate.objects.filter(student=s, template_id__in=chosen_ids).exclude(template=t).first()
            existing = IssuedCertificate.objects.filter(student=s, template=t).first()
            if existing:
                continue
            gender = s.gender or guess_gender(s.first_name)
            if old:
                old.template = t
                old.gender = gender
                old.save()
                IssuedCertificate.objects.filter(student=s, template_id__in=chosen_ids).exclude(pk=old.pk).delete()
                moved += 1
            else:
                IssuedCertificate.objects.create(
                    template=t, student=s, student_name=s.get_full_name(), gender=gender,
                    memorization_text=memorization_text(s), hall_name=s.hall.name if s.hall else '',
                    issued_by=request.user)
                created += 1
        if request.POST.get('publish') == '1':
            CertificateTemplate.objects.filter(pk__in=chosen_ids).update(is_published=True)
        parts = []
        if created:
            parts.append('إصدار ' + count_ar(created, 'شهادة', 'شهادتين', 'شهادات', 'شهادة'))
        if moved:
            parts.append('نقل ' + count_ar(moved, 'شهادة', 'شهادتين', 'شهادات', 'شهادة') + ' لنموذج أنسب')
        messages.success(request, ('تم ' + ' و'.join(parts) + ' ✅') if parts else 'كل الطلاب لديهم شهاداتهم بالفعل ✅')
        q = '&'.join(f'use={i}' for i in chosen_ids) + (f'&hall={hall}' if hall else '')
        return redirect(reverse('certificates:distribute') + '?chosen=1&' + q)
