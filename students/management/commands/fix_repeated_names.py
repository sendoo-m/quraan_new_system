"""
إصلاح تكرار الاسم الأول في الأسماء المسجلة قديماً.

كانت صفحة التسجيل تطلب «الاسم الأول» ثم «اسم الرباعي»، فكتب كثير من الأهل الاسم كاملاً
في الخانة الثانية فظهر «أدهم أدهم عمرو محمد طوسون». هذا الأمر:
  1) يحذف التكرار من باقي الاسم للطلاب وكل الحسابات.
  2) يصحّح اسم ولي الأمر اللي اتسمّى باسم ابنه كاملاً (من الاستيراد):
     «يوسف خالد مجدي محمد» (ابنه يوسف) → «خالد مجدي محمد».
  3) لو الطفل متسجّل أكتر من مرة عند نفس ولي الأمر (مرة بالاسم المتكرر ومرة صح)،
     يحتفظ بالتسجيل اللي عليه بيانات أكتر، والباقي يتشطب من القوائم بسبب «تسجيل مكرر»
     (مش بيتمسح، ويرجع بالـ --undo أو من «استرجاع» في الأدمن).

    python manage.py fix_repeated_names --dry-run            # عرض بدون حفظ
    python manage.py fix_repeated_names --report names.xlsx  # حفظ + شيت بكل تغيير
    python manage.py fix_repeated_names --undo names.xlsx    # رجوع عن التعديل من الشيت
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import User
from accounts.utils import normalize_ar_name, split_full_name, strip_repeated_first_name
from students.models import Student

KINDS = {'student': Student, 'user': User}


def _clean(value):
    return ' '.join((value or '').split())


def _activity(student):
    """كمية البيانات المرتبطة بالطالب (حضور، متابعات، تقييمات، شهادات، سور) لاختيار التسجيل الأساسي."""
    total = student.memorized_surahs.count()
    for rel in Student._meta.related_objects:
        if rel.one_to_many:
            total += getattr(student, rel.get_accessor_name()).count()
    return total


def _state(student):
    return {'status': student.status, 'hall': student.hall_id, 'last_hall': student.last_hall_id,
            'removed_at': student.removed_at.isoformat() if student.removed_at else None,
            'removal_reason': student.removal_reason}


def find_fixes():
    """
    التغييرات المطلوبة: قائمة dict فيها kind, pk, why, old_first, old_last, new_first, new_last.
    """
    fixes = []
    students = list(Student.objects.order_by('id'))

    # 1) الطلاب: «أدهم» + «أدهم عمرو محمد طوسون» — مع اكتشاف الطفل المتسجّل مرتين
    groups = {}
    for s in students:
        new_last = strip_repeated_first_name(s.first_name, s.last_name)
        groups.setdefault((s.parent_id, s.first_name, new_last), []).append((s, new_last))
    for (_parent, first, new_last), members in groups.items():
        needs_fix = [(s, nl) for s, nl in members if nl != _clean(s.last_name)]
        if not needs_fix:
            continue
        if len(members) == 1:
            s, nl = members[0]
            fixes.append(dict(kind='student', pk=s.pk, why='تكرار الاسم الأول',
                              old_first=s.first_name, old_last=s.last_name,
                              new_first=s.first_name, new_last=nl))
            continue
        # نفس الطفل متسجّل أكتر من مرة: نحتفظ بصاحب أكبر بيانات، والاسم الصحيح يكسب عند التعادل
        keeper = max(members, key=lambda m: (_activity(m[0]), m[1] == _clean(m[0].last_name), -m[0].pk))[0]
        for s, nl in members:
            if s.pk == keeper.pk:
                if nl != _clean(s.last_name):
                    fixes.append(dict(kind='student', pk=s.pk, why='تكرار الاسم الأول',
                                      old_first=s.first_name, old_last=s.last_name,
                                      new_first=s.first_name, new_last=nl))
                continue
            # النسخة الزيادة: تتشطب من القوائم وتاخد اسم مميّز علشان ما يتعارضش مع الأصلي
            fixes.append(dict(kind='student', pk=s.pk, why=f'تسجيل مكرر للطالب #{keeper.pk}',
                              old_first=s.first_name, old_last=s.last_name,
                              new_first=s.first_name, new_last=f'{nl} (مكرر #{s.pk})',
                              remove=True))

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

    # 3) باقي الحسابات: «محمد» + «محمد سامي توفيق» — للمراجعة فقط، لأن «محمد محمد سامي»
    #    ممكن يكون اسم حقيقي (الابن على اسم أبوه). لا تتغير تلقائياً.
    for u in User.objects.only('id', 'first_name', 'last_name').order_by('id'):
        if u.pk in renamed:
            continue
        new_last = strip_repeated_first_name(u.first_name, u.last_name)
        if new_last != _clean(u.last_name):
            fixes.append(dict(kind='review', pk=u.pk, why='للمراجعة اليدوية — لم يتغير (ممكن يكون اسمه كده فعلاً)',
                              old_first=u.first_name, old_last=u.last_name,
                              new_first=u.first_name, new_last=new_last))
    return fixes


def apply_fixes(fixes):
    """الشطب الأول (بيغيّر اسم النسخة الزيادة) وبعدين تصحيح الأسماء، علشان ما يحصلش تعارض."""
    ordered = sorted(fixes, key=lambda f: not f.get('remove'))
    now = timezone.now()
    with transaction.atomic():
        for f in ordered:
            if f.get('remove'):
                s = Student.objects.get(pk=f['pk'])
                f['state'] = _state(s)
                if s.status != Student.STATUS_WITHDRAWN:
                    s.last_hall = s.hall or s.last_hall
                    s.hall = None
                    s.status = Student.STATUS_WITHDRAWN
                    s.removed_at = now
                s.removal_reason = 'duplicate'
                s.last_name = f['new_last'][:150]
                s.save()
            elif f['kind'] in KINDS:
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
            key = ('تسجيلات مكررة تتشطب' if f.get('remove') else 'طلاب') if f['kind'] == 'student' else (
                'أولياء أمور باسم أبنائهم' if f['kind'] == 'user' else 'حسابات للمراجعة اليدوية (لم تتغير)')
            counts[key] = counts.get(key, 0) + 1
        self.stdout.write(' — '.join(f'{k}: {v}' for k, v in counts.items()) or 'لا يوجد تكرار')

        for f in fixes:
            if f.get('remove'):
                self.stdout.write(f"  مكرر: #{f['pk']} {f['old_first']} {f['old_last']} — {f['why']}")
            elif f['kind'] == 'review':
                self.stdout.write(f"  راجعه بنفسك (حساب #{f['pk']}): {f['old_first']} {f['old_last']}")
        if not opts['dry_run']:
            apply_fixes(fixes)
        if opts['report']:
            self._write_report(opts['report'], fixes)
            self.stdout.write(f'شيت المراجعة: {opts["report"]}')
        if opts['dry_run']:
            self.stdout.write(self.style.WARNING('تجربة فقط — لم يُحفظ شيء'))
            return
        done = sum(1 for f in fixes if f['kind'] in KINDS)
        self.stdout.write(self.style.SUCCESS(f'تم تصحيح {done} اسم'))

    def _write_report(self, path, fixes):
        from openpyxl import Workbook
        from openpyxl.styles import Font
        wb = Workbook()
        ws = wb.active
        ws.title = 'الأسماء'
        ws.sheet_view.rightToLeft = True
        ws.append(['النوع', 'id', 'السبب', 'الاسم قبل', 'الاسم بعد', 'الاسم الأول القديم', 'باقي الاسم القديم',
                   'الحالة القديمة (للرجوع)'])
        for c in ws[1]:
            c.font = Font(bold=True)
        for f in fixes:
            ws.append([f['kind'], f['pk'], f['why'], f"{f['old_first']} {f['old_last']}",
                       f"{f['new_first']} {f['new_last']}", f['old_first'], f['old_last'],
                       json.dumps(f['state']) if f.get('state') else ''])
        for col, w in zip('ABCDEFGH', (9, 7, 26, 42, 42, 18, 40, 30)):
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
            rows = list(ws.iter_rows(min_row=2, values_only=True))
            # الأسماء الأول (عكس ترتيب التنفيذ) وبعدين النسخ المشطوبة، علشان ما يحصلش تعارض
            rows.sort(key=lambda r: bool(r[7] if len(r) > 7 else None))
            for row in rows:
                kind, pk, _why, _before, _after, old_first, old_last = row[:7]
                state = row[7] if len(row) > 7 else None
                if kind not in KINDS or not pk:
                    continue
                changes = {'first_name': old_first or '', 'last_name': old_last or ''}
                if state:
                    st = json.loads(state)
                    changes.update(status=st['status'], hall_id=st['hall'], last_hall_id=st['last_hall'],
                                   removed_at=st['removed_at'], removal_reason=st['removal_reason'] or '')
                n += KINDS[kind].objects.filter(pk=pk).update(**changes)
        self.stdout.write(self.style.SUCCESS(f'رجعت {n} اسم كما كانت'))
