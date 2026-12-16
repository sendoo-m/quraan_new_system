"""
محاكاة التسكين التلقائي على القاعات الحقيقية — بدون حفظ أي شيء.

    python manage.py simulate_assignment
    python manage.py simulate_assignment --ref 2027-07-01

يسجّل طلاباً وهميين بأعمار ومستويات حفظ مختلفة عبر صفحة التسجيل الفعلية، ويعرض أين سُكّن
كل منهم ولماذا، ثم يتراجع عن كل التغييرات (rollback) فلا تتأثر البيانات.
"""
from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction
from django.test import Client
from django.test.utils import setup_test_environment

from accounts.models import SiteSettings
from quran.models import Surah
from students.age_policy import clear_cache
from students.models import Student
from students.utils import is_beyond_classification

# (الاسم, سنوات, أشهر, أجزاء كاملة من جزء عمّ, سور إضافية)
CASES = [
    ('آدم', 3, 2, 0, ()), ('بلال', 3, 6, 0, ()), ('تميم', 4, 0, 0, ('الفاتحة', 'الناس', 'الفلق', 'الإخلاص')),
    ('ثابت', 5, 3, 0, ()), ('جود', 6, 0, 1, ()), ('حمزة', 6, 5, 2, ()), ('خديجة', 7, 0, 3, ()),
    ('دانة', 8, 0, 0, ()), ('ذكرى', 8, 6, 1, ()), ('رامي', 9, 0, 2, ()), ('زينب', 9, 6, 5, ()),
    ('سليم', 10, 6, 6, ()), ('شهد', 11, 0, 4, ()), ('صهيب', 12, 0, 3, ()), ('ضحى', 12, 0, 8, ()),
    ('طارق', 13, 0, 0, ()), ('ظافر', 15, 0, 12, ()), ('عائشة', 18, 0, 30, ()),
]


class _Rollback(Exception):
    pass


class Command(BaseCommand):
    help = 'محاكاة التسكين التلقائي لطلاب وهميين ثم التراجع عن كل شيء'

    def add_arguments(self, parser):
        parser.add_argument('--ref', help='تاريخ احتساب السن YYYY-MM-DD (الافتراضي: من الإعدادات أو اليوم)')

    def handle(self, *args, **opts):
        setup_test_environment()
        try:
            with transaction.atomic():
                self._run(opts)
                raise _Rollback
        except _Rollback:
            self.stdout.write(self.style.SUCCESS('\n↩️  تم التراجع عن كل التغييرات — لم يُحفظ شيء.'))

    def _run(self, opts):
        st = SiteSettings.get_settings()
        if opts.get('ref'):
            st.age_reference_date = date.fromisoformat(opts['ref'])
        st.allow_registration = True
        st.auto_assign_halls = True
        st.save()
        clear_cache()
        ref = st.age_reference_date or date.today()
        last = st.classification_last_juz
        self.stdout.write(f'تاريخ احتساب السن: {ref} | الحد الأدنى: {st.get_min_age_months_display()} | '
                          f'التصنيف حتى جزء {last}\n')

        client = Client(HTTP_HOST='localhost')
        ok_all = True
        for i, (name, y, m, full_juz, extra) in enumerate(CASES):
            total = y * 12 + m
            yy, mm = ref.year - total // 12, ref.month - total % 12
            if mm <= 0:
                yy, mm = yy - 1, mm + 12
            ids = list(Surah.objects.filter(juz__gte=31 - full_juz).values_list('pk', flat=True)) if full_juz else []
            ids += list(Surah.objects.filter(name_arabic__in=extra).values_list('pk', flat=True))
            r = client.post('/', {
                'parent-first_name': 'محاكاة', 'parent-last_name': f'ولي {i}', 'parent-username': f'sim_parent_{i}',
                'parent-phone': f'0100000{i:04d}', 'parent-password': 'Sim-Pass-2026', 'parent-password_confirm': 'Sim-Pass-2026',
                'student-first_name': name, 'student-last_name': 'محاكاة التسكين', 'student-gender': 'm',
                'student-date_of_birth': date(yy, mm, 1).isoformat(), 'student-memorized_surahs': ids,
            })
            client.logout()
            label = f'{name:<6} {y:>2}س {m}ش  حفظ {full_juz:>2} جزء'
            s = Student.objects.filter(first_name=name, last_name='محاكاة التسكين').first()
            if not s:
                errs = []
                if r.context and r.context.get('student_form') is not None:
                    errs = [e for es in r.context['student_form'].errors.values() for e in es]
                self.stdout.write(f'⛔ {label} → رُفض التسجيل: {"؛ ".join(errs)}')
                continue
            h = s.hall
            if not h:
                self.stdout.write(f'⏳ {label} → بدون قاعة ({s.get_status_display()})')
                continue
            done = s.get_completed_juz_count()
            problems = []
            if h.age_group and not (h.age_group.min_age <= s.calculate_age() <= h.age_group.max_age):
                problems.append('السن خارج نطاق القاعة')
            if done < h.required_completed_juz_count:
                problems.append('الحفظ أقل من شرط القاعة')
            if is_beyond_classification(done, last) and not h.is_advanced:
                problems.append('حافظ بعد حد التصنيف لكن القاعة ليست مستوى أعلى')
            if h.is_advanced and h.required_completed_juz_count == 0 and not is_beyond_classification(done, last):
                problems.append('مبتدئ في قاعة مستوى أعلى')
            ok_all &= not problems
            mark = '✅' if not problems else '❌'
            info = f'(سن {h.age_group.min_age}–{h.age_group.max_age}، جزء {h.current_juz}، شرط {h.required_completed_juz_count}' \
                   f'{"، مستوى أعلى" if h.is_advanced else ""})' if h.age_group else ''
            self.stdout.write(f'{mark} {label} → {h.name} {info} {"؛ ".join(problems)}')

        self.stdout.write('\n' + ('✅ كل التسكينات متسقة مع القواعد' if ok_all else '❌ توجد تسكينات تحتاج مراجعة'))
