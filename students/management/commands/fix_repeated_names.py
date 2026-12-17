"""
إصلاح تكرار الاسم الأول في الأسماء المسجلة قديماً.

كانت صفحة التسجيل تطلب «الاسم الأول» ثم «اسم الرباعي»، فكتب كثير من الأهل الاسم كاملاً
في الخانة الثانية فظهر «أدهم أدهم عمرو محمد طوسون». هذا الأمر:
  1) يحذف التكرار من باقي الاسم للطلاب وكل الحسابات.
  2) يصحّح اسم ولي الأمر اللي اتسمّى باسم ابنه كاملاً (من الاستيراد):
     «يوسف خالد مجدي محمد» (ابنه يوسف) → «خالد مجدي محمد».

    python manage.py fix_repeated_names --dry-run            # عرض بدون حفظ
    python manage.py fix_repeated_names --report names.xlsx  # حفظ + شيت بكل تغيير
    python manage.py fix_repeated_names --undo names.xlsx    # رجوع عن التعديل من الشيت
"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import User
from accounts.utils import normalize_ar_name, split_full_name, strip_repeated_first_name
from students.models import Student

KINDS = {'student': Student, 'user': User}


def _clean(value):
    return ' '.join((value or '').split())


def find_fixes():
    """
    التغييرات المطلوبة: قائمة dict فيها kind, pk, why, old_first, old_last, new_first, new_last.
    """
    fixes = []
    students = list(Student.objects.only('id', 'first_name', 'last_name', 'parent_id').order_by('id'))

    # 1) الطلاب: «أدهم» + «أدهم عمرو محمد طوسون»
    for s in students:
        new_last = strip_repeated_first_name(s.first_name, s.last_name)
        if new_last != _clean(s.last_name):
            fixes.append(dict(kind='student', pk=s.pk, why='تكرار الاسم الأول',
                              old_first=s.first_name, old_last=s.last_name,
                              new_first=s.first_name, new_last=new_last))

    # 2) ولي أمر اسمه = اسم ابنه كاملاً → اسمه هو باقي اسم الابن (الأب والجد والعائلة)
    children = {}
    for s in students:
        children.setdefault(s.parent_id, []).append(s)
    renamed = set()
    for p in User.objects.filter(role=User.ROLE_PARENT).only('id', 'first_name', 'last_name').order_by('id'):
        full = normalize_ar_name(f'{p.first_name} {p.last_name}')
        for c in children.get(p.pk, []):
            father_chain = strip_repeated_first_name(c.first_name, c.last_name)
            if father_chain == _clean(c.last_name) or not father_chain:
                continue  # اسم الابن مكتوب صح، مفيش حاجة نستنتجها
            if full in (normalize_ar_name(c.last_name), normalize_ar_name(f'{c.first_name} {c.last_name}')):
                first, last = split_full_name(father_chain)
                fixes.append(dict(kind='user', pk=p.pk, why=f'ولي أمر باسم ابنه ({c.first_name})',
                                  old_first=p.first_name, old_last=p.last_name,
                                  new_first=first, new_last=last))
                renamed.add(p.pk)
                break

    # 3) باقي الحسابات: «محمد» + «محمد سامي توفيق»
    for u in User.objects.only('id', 'first_name', 'last_name').order_by('id'):
        if u.pk in renamed:
            continue
        new_last = strip_repeated_first_name(u.first_name, u.last_name)
        if new_last != _clean(u.last_name):
            fixes.append(dict(kind='user', pk=u.pk, why='تكرار الاسم الأول',
                              old_first=u.first_name, old_last=u.last_name,
                              new_first=u.first_name, new_last=new_last))
    return fixes


def apply_fixes(fixes):
    with transaction.atomic():
        for f in fixes:
            KINDS[f['kind']].objects.filter(pk=f['pk']).update(
                first_name=f['new_first'][:150], last_name=f['new_last'][:150])
    return len(fixes)


class Command(BaseCommand):
    help = 'يحذف تكرار الاسم الأول من الأسماء ويصحّح أولياء الأمور المسمَّين باسم أبنائهم'

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true', help='عرض التغييرات بدون حفظ')
        parser.add_argument('--report', help='ملف Excel يُكتب فيه كل تغيير (للمراجعة والرجوع)')
        parser.add_argument('--undo', help='ملف Excel من تشغيل سابق: يرجّع الأسماء القديمة')

    def handle(self, *args, **opts):
        if opts['undo']:
            return self._undo(opts['undo'])

        fixes = find_fixes()
        for f in fixes[:12]:
            self.stdout.write(f"  {f['kind']:7} #{f['pk']}: {f['old_first']} {f['old_last']}  →  "
                              f"{f['new_first']} {f['new_last']}")
        if len(fixes) > 12:
            self.stdout.write(f'  … و {len(fixes) - 12} غيرهم')
        counts = {}
        for f in fixes:
            key = 'طلاب' if f['kind'] == 'student' else (
                'أولياء أمور باسم أبنائهم' if f['why'].startswith('ولي أمر') else 'حسابات')
            counts[key] = counts.get(key, 0) + 1
        self.stdout.write(' — '.join(f'{k}: {v}' for k, v in counts.items()) or 'لا يوجد تكرار')

        if opts['report']:
            self._write_report(opts['report'], fixes)
            self.stdout.write(f'شيت المراجعة: {opts["report"]}')
        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('تجربة فقط — لم يُحفظ شيء'))
            return
        apply_fixes(fixes)
        self.stdout.write(self.style.SUCCESS(f'تم تصحيح {len(fixes)} اسم'))

    def _write_report(self, path, fixes):
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = 'الأسماء'
        ws.sheet_view.rightToLeft = True
        ws.append(['النوع', 'id', 'السبب', 'الاسم قبل', 'الاسم بعد', 'الاسم الأول القديم', 'باقي الاسم القديم'])
        for c in ws[1]:
            c.font = Font(bold=True)
        for f in fixes:
            ws.append([f['kind'], f['pk'], f['why'], f"{f['old_first']} {f['old_last']}",
                       f"{f['new_first']} {f['new_last']}", f['old_first'], f['old_last']])
        for col, w in zip('ABCDEFG', (9, 7, 26, 42, 42, 18, 40)):
            ws.column_dimensions[col].width = w
        wb.save(path)

    def _undo(self, path):
        from openpyxl import load_workbook
        try:
            ws = load_workbook(path).active
        except Exception as e:
            raise CommandError(f'تعذّر فتح الملف: {e}')
        n = 0
        with transaction.atomic():
            for row in ws.iter_rows(min_row=2, values_only=True):
                kind, pk, *_rest, old_first, old_last = row
                if kind in KINDS and pk:
                    n += KINDS[kind].objects.filter(pk=pk).update(
                        first_name=old_first or '', last_name=old_last or '')
        self.stdout.write(self.style.SUCCESS(f'رجعت {n} اسم كما كانت'))
