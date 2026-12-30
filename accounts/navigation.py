"""
القائمة الجانبية وشريط الموبايل السفلي — تُبنى حسب الدور من مكان واحد.
كل عنصر: (العنوان، الأيقونة، الرابط، شارة اختيارية). العنصر النشط يُحدَّد بأطول بادئة مطابقة للمسار.
"""
from django.urls import reverse


def _i(label, icon, name, *args, badge=None, query=''):
    return {'label': label, 'icon': icon, 'url': reverse(name, args=args) + query, 'badge': badge}


def build_menu(user):
    from students.models import Student
    groups = []
    if user.is_parent:
        groups.append(('', [
            _i('الرئيسية', 'bi-house-heart', 'dashboard:parent'),
            _i('شهادات أبنائي', 'bi-award', 'certificates:mine'),
            _i('تسجيل ابن جديد', 'bi-person-plus', 'students:register'),
            _i('بياناتي', 'bi-person-gear', 'dashboard:parent_profile'),
        ]))
        bottom = [groups[0][1][0], groups[0][1][1], groups[0][1][2], groups[0][1][3]]
        return groups, bottom

    manager, gsup = user.is_general_manager, user.is_general_supervisor
    home = {'general_manager': 'dashboard:manager', 'general_supervisor': 'dashboard:supervisor',
            'hall_supervisor': 'dashboard:hall_supervisor', 'teacher': 'dashboard:teacher'}.get(user.role, 'accounts:dashboard')
    pending = None
    if manager or gsup:
        pending = Student.objects.filter(status__in=[Student.STATUS_PENDING, Student.STATUS_REJECTED]).count() or None

    today = [_i('الرئيسية', 'bi-grid-1x2', home)]
    if not user.is_teacher or manager or gsup:
        today.append(_i('الحضور', 'bi-check2-square', 'attendance:students'))
        today.append(_i('المتابعة اليومية', 'bi-journal-plus', 'evaluations:add_followup'))
    if user.is_teacher:
        for h in user.teaching_halls.all()[:4]:
            today.append({'label': 'تقييم ' + h.name[:22], 'icon': 'bi-star-half',
                          'url': reverse('evaluations:evaluate_hall', args=[h.pk]), 'badge': None})
    if manager or gsup:
        today.append(_i('التقييمات', 'bi-star-half', 'evaluations:evaluate_hall_select'))
    groups.append(('اليوم', today))

    people = [_i('الطلاب', 'bi-mortarboard', 'students:list', badge=pending)]
    if manager or gsup:
        people.append(_i('التسجيلات المكررة', 'bi-people', 'students:duplicates'))
    groups.append(('الطلاب', people))

    halls = [_i('القاعات', 'bi-building', 'halls:list'), _i('جداول القاعات', 'bi-calendar3', 'halls:all_schedules')]
    if manager or gsup:
        halls.insert(1, _i('الجدول الموحد', 'bi-calendar3-week', 'halls:unified'))
    groups.append(('القاعات والجداول', halls))

    if not user.is_teacher or manager or gsup:
        reports = [
            _i('سجل المتابعات', 'bi-journal-text', 'evaluations:all_followups'),
            _i('تقرير الحضور', 'bi-bar-chart-line', 'attendance:report'),
            _i('إجمالي حضور الطلاب', 'bi-clipboard-data', 'attendance:students_summary'),
        ]
        groups.append(('السجلات والتقارير', reports))

    if manager or gsup:
        groups.append(('الموظفون', [
            _i('تسجيل حضور الموظفين', 'bi-person-check', 'attendance:staff_mark'),
            _i('كشف الموظفين', 'bi-person-lines-fill', 'attendance:staff'),
            _i('تقرير الموظفين', 'bi-file-earmark-bar-graph', 'attendance:staff_report'),
        ]))
        groups.append(('التميّز', [_i('الشهادات', 'bi-award', 'certificates:home')]))

    if manager:
        groups.append(('الإدارة', [
            _i('الإعدادات العامة', 'bi-gear', 'settings:home'),
            _i('المستخدمون', 'bi-person-badge', 'settings:users'),
            _i('صلاحيات الأدوار', 'bi-shield-lock', 'settings:role_permissions'),
            _i('الفئات العمرية', 'bi-diagram-3', 'settings:age_groups'),
        ]))

    if user.is_teacher and not (manager or gsup):
        bottom = [today[0]] + today[1:3] + [people[0]]
    else:
        bottom = [today[0], today[1], today[2], people[0]]
    return groups, bottom


SHORT = {'المتابعة اليومية': 'المتابعة', 'تسجيل ابن جديد': 'تسجيل ابن', 'شهادات أبنائي': 'الشهادات'}


def mark_active(groups, bottom, path):
    best, best_len = None, 0
    for _, items in groups:
        for it in items:
            u = it['url'].split('?')[0]
            if path == u or (u != '/' and path.startswith(u) and len(u) > best_len):
                if len(u) >= best_len:
                    best, best_len = u, len(u)
    for _, items in groups:
        for it in items:
            it['active'] = it['url'].split('?')[0] == best
    for it in bottom:
        it['short'] = SHORT.get(it['label'], it['label'])
        it['active'] = it['url'].split('?')[0] == best
    return best


def nav_context(request):
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return {}
    if getattr(request, 'program_code', 'summer') == 'morning' and (user.is_general_manager or user.is_teacher or user.is_parent):
        items = [_i('أبنائي والبرامج', 'bi-people', 'morning:portal'),
                 _i('شهادات الصباحية', 'bi-award', 'morning:certificates:mine'),
                 _i('شهادات الصيفية', 'bi-award', 'certificates:mine'),
                 _i('بياناتي', 'bi-person-gear', 'dashboard:parent_profile')] if user.is_parent else [
            _i('المقرأة الصباحية', 'bi-sunrise', 'morning:dashboard'),
            _i('طلاب الصباحية', 'bi-mortarboard', 'morning:students'),
            _i('القاعات', 'bi-building', 'morning:halls'),
            _i('التقييمات', 'bi-star-half', 'morning:evaluations'),
            _i('المتابعة اليومية', 'bi-journal-text', 'morning:followups'),
            _i('حضور المعلمين', 'bi-person-check', 'morning:teacher_attendance'),
            _i('التقارير', 'bi-bar-chart', 'morning:reports')]
        if user.is_general_manager:
            items += [_i('الشهادات', 'bi-award', 'morning:certificates:home'),
                      _i('استثناءات الشهادات', 'bi-person-dash', 'morning:exclusions'),
                      _i('إعدادات الصباحية', 'bi-gear', 'morning:settings'),
                      _i('الترقية السنوية', 'bi-arrow-up-square', 'morning:promotions'),
                      _i('سجل العمليات', 'bi-clock-history', 'morning:logs')]
        groups = [('البرامج', items)]
        bottom = list(items[:4])
        active_path = request.path
        route = getattr(getattr(request, 'resolver_match', None), 'url_name', '')
        if route in ('evaluate', 'evaluate_hall', 'evaluation_select'):
            active_path = reverse('morning:evaluations')
        elif route in ('followup', 'followup_select'):
            active_path = reverse('morning:followups')
        mark_active(groups, bottom, active_path)
        from morning.dashboard import quick_actions as morning_quick_actions
        return {'NAV_GROUPS': groups, 'NAV_BOTTOM': bottom, 'NAV_ACTIVE_LABEL': 'المقرأة الصباحية',
                'NAV_QUICK': morning_quick_actions(user)}
    try:
        groups, bottom = build_menu(user)
        from accounts.models import SiteSettings
        if SiteSettings.get_settings().morning_enabled and (user.is_general_manager or user.is_teacher or user.is_parent):
            groups.insert(0, ('البرامج', [_i('أبنائي والبرامج' if user.is_parent else 'المقرأة الصباحية', 'bi-sunrise',
                'morning:portal' if user.is_parent else 'morning:dashboard')]))
        from .role_permissions import has_extra_permission
        existing = {item['url'] for _, items in groups for item in items}
        additions = []
        for section, label, icon, url in [
            ('students', 'الطلاب', 'bi-mortarboard', 'students:list'),
            ('halls', 'القاعات', 'bi-building', 'halls:list'),
            ('attendance', 'حضور الطلاب', 'bi-check2-square', 'attendance:students'),
            ('attendance', 'حضور الموظفين', 'bi-person-check', 'attendance:staff'),
            ('evaluations', 'سجل المتابعات', 'bi-journal-text', 'evaluations:all_followups'),
            ('certificates', 'الشهادات', 'bi-award', 'certificates:home')]:
            if has_extra_permission(user, section, 'view') and reverse(url) not in existing:
                additions.append(_i(label, icon, url))
        if has_extra_permission(user, 'evaluations', 'add') and reverse('evaluations:add_followup') not in existing:
            additions.append(_i('إضافة متابعة', 'bi-journal-plus', 'evaluations:add_followup'))
        if additions:
            groups.append(('الصلاحيات الإضافية', additions))
    except Exception:  # لا نُسقط الصفحة بسبب القائمة
        return {}
    best = mark_active(groups, bottom, request.path)
    label = ''
    for _, items in groups:
        for it in items:
            if it.get('active'):
                label = it['label']
    return {'NAV_GROUPS': groups, 'NAV_BOTTOM': bottom, 'NAV_ACTIVE_LABEL': label,
            'NAV_QUICK': quick_actions(user)}


def quick_actions(user):
    """زر «+» في الشريط العلوي: أكثر ما يحتاجه كل دور بضغطة واحدة."""
    if user.is_parent:
        return [_i('تسجيل ابن جديد', 'bi-person-plus', 'students:register')]
    acts = []
    if user.is_general_manager or user.is_general_supervisor:
        acts.append(_i('تسجيل طالب جديد', 'bi-person-plus', 'students:register'))
    if not user.is_teacher or user.is_general_manager or user.is_general_supervisor:
        acts.append(_i('تسجيل حضور الطلاب', 'bi-check2-square', 'attendance:students'))
        acts.append(_i('إضافة متابعة يومية', 'bi-journal-plus', 'evaluations:add_followup'))
    if user.is_general_manager or user.is_general_supervisor:
        acts.append(_i('تسجيل حضور الموظفين', 'bi-person-check', 'attendance:staff_mark'))
    if user.is_teacher:
        for h in user.teaching_halls.all()[:4]:
            acts.append({'label': 'تقييم ' + h.name[:26], 'icon': 'bi-star-half',
                         'url': reverse('evaluations:evaluate_hall', args=[h.pk]), 'badge': None})
    return acts
