"""
استيراد ملفات Excel المصدَّرة من لوحة الأدمن (Subject / ScheduleTemplate / AgeGroup / Hall / Student)
إلى قاعدة البيانات الحالية بالترتيب الصحيح، مع حل مشاكل الاستيراد المعتادة:

- كل سجل يُحدَّث بنفس رقمه (id) أو يُنشأ — لا تكرار عند إعادة التشغيل.
- أسماء الفئات العمرية المكررة («من 4-5 سنوات» ×3) تُحل بتوزيع فئة مختلفة لكل قاعة.
- الحسابات غير الموجودة تُنشأ تلقائيًا:
    * ولي الأمر: رقمه = رقم طوارئ ابنه (لو صحيح وغير مستخدم)، وكلمة السر = رقمه، وإلا كلمة سر مؤقتة موحّدة.
    * المعلم / مشرف القاعة / المشرف العام: بالدور المناسب وكلمة سر مؤقتة موحّدة.
- يكتب ملف Excel بالحسابات التي أُنشئت وكلمات سرها.

الاستخدام:
    python manage.py import_exports <مجلد الملفات> --dry-run        # تجربة بدون حفظ + تقرير
    python manage.py import_exports <مجلد الملفات> --accounts-out accounts.xlsx
"""
import os
import re
import secrets
from collections import Counter, defaultdict
from datetime import date, datetime

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from accounts.utils import normalize_phone, strip_repeated_first_name
from halls.models import Hall, ScheduleTemplate, Subject
from quran.models import Surah
from students.models import AgeGroup, Student

FILES = ['Subject', 'ScheduleTemplate', 'AgeGroup', 'Hall', 'Student']
EG_MOBILE = re.compile(r'^01[0125]\d{8}$')


class DryRun(Exception):
    pass


def _rows(path):
    import openpyxl
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h).strip() if h is not None else '' for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if any(v not in (None, '') for v in r)]


def _s(v):
    return '' if v is None else str(v).strip()


def _b(v, default=True):
    if v is None or v == '':
        return default
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in ('1', 'true', 'yes', 'نعم', 'صح')


def _d(v):
    if v in (None, ''):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%Y/%m/%d', '%Y-%m-%d %H:%M:%S'):
        try:
            return datetime.strptime(str(v).strip(), fmt).date()
        except ValueError:
            pass
    return None


def _norm_name(s):
    return re.sub(r'\s+', '', _s(s))


class Command(BaseCommand):
    help = 'استيراد ملفات Excel المصدّرة (المواد، الجداول، الفئات، القاعات، الطلاب) مع إنشاء الحسابات الناقصة'

    def add_arguments(self, parser):
        parser.add_argument('folder', help='المجلد الذي فيه ملفات Excel (أسماؤها تحتوي Student / Hall / ...)')
        parser.add_argument('--dry-run', action='store_true', help='تجربة كاملة ثم تراجع بدون حفظ')
        parser.add_argument('--staff-password', default='', help='كلمة السر المؤقتة للموظفين الجدد (افتراضيًا تُولَّد)')
        parser.add_argument('--accounts-out', default='', help='مسار ملف Excel لحفظ الحسابات المنشأة')

    # ──────────────────────────────────────────────────────────────
    def handle(self, folder, dry_run=False, staff_password='', accounts_out='', **o):
        if not os.path.isdir(folder):
            raise CommandError(f'المجلد غير موجود: {folder}')
        found = {}
        for key in FILES:
            names = [f for f in os.listdir(folder) if f.endswith('.xlsx') and re.search(rf'(^|[-_ ]){key}[-_ .]', f)]
            if names:
                found[key] = os.path.join(folder, sorted(names)[-1])
        if not found:
            raise CommandError('لم أجد أي ملف من: ' + ', '.join(FILES))
        self.temp_pw = staff_password or ('Quran-' + secrets.token_hex(3))
        self.report = Counter()
        self.notes = []
        self.accounts = []
        try:
            with transaction.atomic():
                for key in FILES:
                    if key in found:
                        getattr(self, f'_import_{key.lower()}')(_rows(found[key]))
                if dry_run:
                    raise DryRun
        except DryRun:
            self.stdout.write(self.style.WARNING('تجربة فقط — لم يُحفظ أي شيء.'))
        self._print(found)
        if accounts_out and self.accounts and not dry_run:
            self._write_accounts(accounts_out)
            self.stdout.write(self.style.SUCCESS(f'ملف الحسابات: {accounts_out}'))

    # ──────────────────────────────────────────────────────────────
    def _upsert(self, model, pk, label, **fields):
        obj, created = model.objects.update_or_create(pk=pk, defaults=fields)
        self.report[f'{label} ' + ('جديد' if created else 'محدَّث')] += 1
        return obj

    def _import_subject(self, rows):
        for r in rows:
            self._upsert(Subject, r['id'], 'مادة', name=_s(r['name']),
                         description=_s(r.get('description')), is_active=_b(r.get('is_active')))

    def _import_scheduletemplate(self, rows):
        for r in rows:
            self._upsert(ScheduleTemplate, r['id'], 'جدول', name=_s(r['name']),
                         description=_s(r.get('description')), is_active=_b(r.get('is_active')))
        if not ScheduleTemplate.objects.filter(is_default=True).exists():
            first = ScheduleTemplate.objects.filter(is_active=True).order_by('pk').first()
            if first:
                ScheduleTemplate.objects.filter(pk=first.pk).update(is_default=True)
        self.notes.append('الجداول استُوردت بأسمائها فقط — ملف تفاصيل الحصص (ScheduleTemplateEntry) لم يُرفق.')

    def _import_agegroup(self, rows):
        for r in rows:
            self._upsert(AgeGroup, r['id'], 'فئة عمرية', name=_s(r['name']),
                         min_age=int(r['min_age']), max_age=int(r['max_age']),
                         order=int(r.get('order') or 0), is_active=_b(r.get('is_active')))

    # ── الحسابات ──
    def _user(self, username, role, phone='', full_name=''):
        username = _s(username)
        if not username:
            return None
        u = User.objects.filter(username=username).first()
        if u:
            return u
        phone = normalize_phone(phone or '')
        if not EG_MOBILE.match(phone) or User.objects.filter(phone=phone).exists():
            phone = ''
        parts = _s(full_name).split()
        u = User(username=username, role=role, phone=phone or None,
                 first_name=(parts[0] if parts else username)[:150], last_name=' '.join(parts[1:])[:150])
        password = phone if (role == User.ROLE_PARENT and phone) else self.temp_pw
        u.set_password(password)
        u.save()
        self.report[f'حساب جديد ({u.get_role_display()})'] += 1
        self.accounts.append((u.get_role_display(), username, u.get_full_name(), phone, password))
        return u

    def _import_hall(self, rows):
        # فئة عمرية لكل قاعة: الاسم قد يتكرر ← نوزّع فئة مختلفة لكل قاعة قدر الإمكان
        by_name = defaultdict(list)
        for ag in AgeGroup.objects.order_by('order', 'pk'):
            by_name[_norm_name(ag.name)].append(ag)
        used = set()
        roles = [('المعلم', 'teacher', User.ROLE_TEACHER), ('مشرف القاعة', 'supervisor', User.ROLE_HALL_SUPERVISOR),
                 ('المشرف العام', 'general_supervisor', User.ROLE_GENERAL_SUPERVISOR)]
        for r in sorted(rows, key=lambda x: x['id']):
            cands = by_name.get(_norm_name(r.get('الفئة العمرية')), [])
            current = Hall.objects.filter(pk=r['id']).values_list('age_group_id', flat=True).first()
            ag = (next((a for a in cands if a.pk == current and a.pk not in used), None)
                  or next((a for a in cands if a.pk not in used), None)
                  or (cands[0] if cands else None))
            if ag is None:
                ag = AgeGroup.objects.order_by('pk').first()
                self.notes.append(f'قاعة «{r["name"]}»: الفئة «{r.get("الفئة العمرية")}» غير موجودة — وُضعت مؤقتًا «{ag}».')
            used.add(ag.pk)
            staff = {}
            for col, field, role in roles:
                staff[field] = self._user(r.get(col), role)
            name = _s(r['name'])
            self._upsert(Hall, r['id'], 'قاعة', name=name, location=_s(r.get('location')), age_group=ag,
                         max_students=int(r.get('max_students') or 30), current_juz=int(r.get('current_juz') or 30),
                         required_completed_juz_count=int(r.get('required_completed_juz_count') or 0),
                         is_active=_b(r.get('is_active')), **staff)
        # نفس قاعدة الترحيلات: القاعات المتقدمة
        Hall.objects.filter(name__contains='مستوى أعلى').update(is_advanced=True)
        Hall.objects.filter(name__contains='الإجازات والختمة').update(is_advanced=True)

    def _import_student(self, rows):
        halls = {_norm_name(h.name): h for h in Hall.objects.all()}
        surahs = {_norm_name(n): pk for pk, n in Surah.objects.values_list('pk', 'name_arabic')}
        # رقم ولي الأمر = أول رقم طوارئ صالح بين أبنائه
        phone_of = {}
        for r in rows:
            p = normalize_phone(_s(r.get('emergency_phone')))
            if r.get('ولي الأمر') and EG_MOBILE.match(p):
                phone_of.setdefault(_s(r['ولي الأمر']), p)
        statuses = {k for k, _ in Student.STATUS_CHOICES}
        for r in sorted(rows, key=lambda x: x['id']):
            parent = self._user(r.get('ولي الأمر'), User.ROLE_PARENT, phone_of.get(_s(r.get('ولي الأمر')), ''),
                                # اسم ولي الأمر = باقي اسم الابن بدون اسمه هو (الأب والجد والعائلة)
                                full_name=strip_repeated_first_name(_s(r.get('first_name')), _s(r.get('last_name'))))
            if parent is None:
                self.notes.append(f'طالب #{r["id"]} {r.get("first_name")}: بدون ولي أمر — تُخطّي.')
                self.report['طالب متخطّى'] += 1
                continue
            hall = halls.get(_norm_name(r.get('القاعة'))) if r.get('القاعة') else None
            if r.get('القاعة') and not hall:
                self.notes.append(f'طالب #{r["id"]}: القاعة «{r["القاعة"]}» غير موجودة — بقي بدون قاعة.')
            status = _s(r.get('status')) or Student.STATUS_ACTIVE
            if status not in statuses:
                status = Student.STATUS_ACTIVE
            first = _s(r['first_name'])
            last = strip_repeated_first_name(first, _s(r.get('last_name')))
            clash = Student.objects.filter(parent=parent, first_name=first, last_name=last).exclude(pk=r['id']).first()
            if clash:  # نفس الطالب مسجّل برقم آخر — حدّث القديم ولا تكرّره
                self.notes.append(f'طالب #{r["id"]} «{first} {last}» موجود برقم #{clash.pk} — دُمج فيه.')
                pk = clash.pk
            else:
                pk = r['id']
            s = Student.objects.filter(pk=pk).first() or Student(pk=pk)
            created = s._state.adding
            s.first_name, s.last_name, s.parent = first, last, parent
            s.date_of_birth = _d(r.get('date_of_birth')) or s.date_of_birth
            s.hall, s.status = hall, status
            s.uses_bus = _b(r.get('uses_bus'), False)
            s.bus_notes = _s(r.get('bus_notes'))
            s.emergency_phone = normalize_phone(_s(r.get('emergency_phone')))[:20]
            s.notes = _s(r.get('notes'))
            s.save()
            reg = _d(r.get('registration_date'))
            if reg:
                Student.objects.filter(pk=s.pk).update(registration_date=reg)
            ids = [surahs[_norm_name(n)] for n in _s(r.get('السور المحفوظة')).split('|') if _norm_name(n) in surahs]
            s.memorized_surahs.set(ids)
            self.report['طالب ' + ('جديد' if created else 'محدَّث')] += 1

    # ──────────────────────────────────────────────────────────────
    def _print(self, found):
        self.stdout.write('الملفات: ' + ', '.join(f'{k}={os.path.basename(v)}' for k, v in found.items()))
        for k, v in sorted(self.report.items()):
            self.stdout.write(f'  {k}: {v}')
        if self.accounts:
            self.stdout.write(f'  كلمة السر المؤقتة للموظفين (ولأولياء الأمور بلا رقم صالح): {self.temp_pw}')
        for n in self.notes[:40]:
            self.stdout.write('  • ' + n)
        if len(self.notes) > 40:
            self.stdout.write(f'  • … و{len(self.notes) - 40} ملاحظة أخرى')

    def _write_accounts(self, path):
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = 'الحسابات الجديدة'
        ws.sheet_view.rightToLeft = True
        ws.append(['الدور', 'اسم المستخدم', 'الاسم', 'رقم الهاتف', 'كلمة السر المؤقتة'])
        for row in self.accounts:
            ws.append(list(row))
        for col, w in zip('ABCDE', (14, 28, 32, 16, 18)):
            ws.column_dimensions[col].width = w
        wb.save(path)
