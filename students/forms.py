from django import forms
from .models import Student
from quran.models import Surah
from django.contrib.auth.password_validation import validate_password
from accounts.models import User, SiteSettings
from accounts.utils import normalize_phone, is_valid_phone, split_full_name, strip_repeated_first_name


def surahs_grouped_by_juz():
    """السور مجمعة بالأجزاء من جزء عمّ (30) نزولاً — ترتيب الحفظ المعتاد للأطفال"""
    groups = {}
    for s in Surah.objects.all().order_by('-juz', '-number'):
        groups.setdefault(s.juz, []).append(s)
    return list(groups.items())


def find_duplicate_student(first_name, last_name, dob, exclude_pk=None):
    """طالب مسجل بنفس الاسم (بعد توحيد الكتابة) ونفس تاريخ الميلاد، غير محذوف من الكشوف"""
    from accounts.utils import normalize_ar_name
    key = normalize_ar_name(f'{first_name} {last_name}')
    qs = Student.all_objects.filter(date_of_birth=dob).exclude(status=Student.STATUS_WITHDRAWN).select_related('parent')
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    for s in qs:
        if normalize_ar_name(s.get_full_name()) == key:
            return s
    return None


def duplicate_message(dup, current_parent=None):
    when = dup.registration_date.strftime('%d/%m/%Y') if dup.registration_date else ''
    if current_parent and dup.parent_id == current_parent.pk:
        return f'«{dup.get_full_name()}» مسجل بالفعل في حسابك منذ {when} — لا داعي للتسجيل مرة أخرى'
    phone = (dup.parent.phone or '') if dup.parent_id else ''
    masked = f' برقم ينتهي بـ {phone[-3:]}' if len(phone) >= 3 else ''
    return (f'«{dup.get_full_name()}» مسجل بالفعل بتاريخ {when}{masked}. '
            'تم استلام تسجيلك السابق — سجّل الدخول بحسابك لمتابعته، أو تواصل مع الإدارة إن كان هناك خطأ')


def _clean_optional_phone(value):
    phone = normalize_phone(value)
    if phone and not is_valid_phone(phone):
        raise forms.ValidationError('رقم الهاتف غير صحيح — اكتب أرقاماً فقط (مثال: 01012345678)')
    return phone


class FullNameMixin:
    """
    حقل واحد «الاسم رباعي» بدل خانتين (الاسم الأول + باقي الاسم).
    كان الأهل يكتبون الاسم كاملاً في الخانة الثانية فيتكرر الاسم الأول
    («أدهم أدهم عمرو محمد طوسون»). الآن النظام يقسّم الاسم بنفسه.
    """
    full_name_min_words = 3
    full_name_label = 'الاسم رباعي'
    full_name_placeholder = 'مثال: أدهم عمرو محمد طوسون'

    def _setup_full_name(self):
        inst = getattr(self, 'instance', None)
        initial = ''
        if inst is not None and inst.pk:
            initial = ' '.join(filter(None, [inst.first_name, inst.last_name]))
        self.fields['full_name'] = forms.CharField(
            label=self.full_name_label, required=False, initial=initial, max_length=150,
            widget=forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': self.full_name_placeholder,
                'autocomplete': 'name',
            }),
        )
        self.fields['first_name'].required = False
        self.fields['last_name'].required = False

    def clean_full_name(self):
        full = ' '.join((self.cleaned_data.get('full_name') or '').split())
        if full:
            inst = getattr(self, 'instance', None)
            # عند التعديل نكتفي بالثنائي حتى لا تتعطل الأسماء القديمة القصيرة
            min_words = 2 if inst is not None and inst.pk else self.full_name_min_words
            if len(full.split()) < min_words:
                word = {2: 'ثنائي', 3: 'ثلاثي', 4: 'رباعي'}.get(min_words, '')
                raise forms.ValidationError(f'اكتب الاسم {word} على الأقل (الاسم واسم الأب والجد)'
                                            if min_words >= 3 else f'اكتب الاسم {word} على الأقل')
            first, last = split_full_name(full)
        else:
            # توافق مع الصفحات القديمة التي ترسل الخانتين
            first = ' '.join((self.cleaned_data.get('first_name') or '').split())
            last = ' '.join((self.cleaned_data.get('last_name') or '').split())
            if not first:
                raise forms.ValidationError('اكتب الاسم')
            last = strip_repeated_first_name(first, last)
            full = f'{first} {last}'.strip()
        self.cleaned_data['first_name'] = first
        self.cleaned_data['last_name'] = last
        return full


class StudentRegistrationForm(FullNameMixin, forms.ModelForm):
    gender = forms.ChoiceField(
        choices=Student.GENDER_CHOICES, widget=forms.RadioSelect, label='النوع',
        error_messages={'required': 'اختر: ولد أم بنت'},
    )
    memorized_surahs = forms.ModelMultipleChoiceField(
        queryset=Surah.objects.all().order_by('number'),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label='السور المحفوظة'
    )

    class Meta:
        model  = Student
        fields = [
            'first_name', 'last_name', 'gender', 'date_of_birth',
            'emergency_phone', 'memorized_surahs',
            'uses_bus', 'bus_notes', 'notes',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'الاسم الأول'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'اسم الرباعي'
            }),
            'date_of_birth': forms.DateInput(attrs={
                'class': 'form-control', 'type': 'date'
            }),
            'emergency_phone': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '01xxxxxxxxx',
                'inputmode': 'tel', 'dir': 'ltr',
            }),
            'bus_notes': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'ملاحظات الباص'
            }),
            'notes': forms.Textarea(attrs={
                'class': 'form-control', 'rows': 3, 'placeholder': 'ملاحظات إضافية'
            }),
            'uses_bus': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'first_name':      'الاسم الأول',
            'last_name':       'اسم الرباعي',
            'date_of_birth':   'تاريخ الميلاد',
            'emergency_phone': 'رقم موبايل الطوارئ',
            'uses_bus':        'الاشتراك في خدمة الباص',
            'bus_notes':       'ملاحظات الباص',
            'notes':           'ملاحظات',
        }

    def __init__(self, *args, parent=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._parent = parent  # ← نمرر ولي الأمر للـ validation
        self._setup_full_name()

    def clean_emergency_phone(self):
        return _clean_optional_phone(self.cleaned_data.get('emergency_phone'))

    def clean_date_of_birth(self):
        from .age_policy import check_registration_age
        dob = self.cleaned_data.get('date_of_birth')
        error = check_registration_age(dob) if dob else None
        if error:
            raise forms.ValidationError(error)
        return dob

    def clean(self):
        cleaned    = super().clean()
        uses_bus   = cleaned.get('uses_bus')
        bus_notes  = cleaned.get('bus_notes')
        first_name = (cleaned.get('first_name') or '').strip()
        last_name  = (cleaned.get('last_name') or '').strip()

        if not uses_bus:
            cleaned['bus_notes'] = ''
        if uses_bus and not bus_notes:
            self.add_error('bus_notes', 'اكتب ملاحظات الباص أو اترك الاشتراك غير مفعل')

        # منع التسجيل المكرر: نفس الاسم (بعد توحيد الكتابة) ونفس تاريخ الميلاد — من أي حساب
        dob = cleaned.get('date_of_birth')
        if first_name and last_name and dob:
            dup = find_duplicate_student(first_name, last_name, dob, exclude_pk=self.instance.pk)
            if dup:
                raise forms.ValidationError(duplicate_message(dup, self._parent))

        # منع تكرار اسم الطالب لنفس ولي الأمر
        if self._parent and first_name and last_name:
            exists = Student.all_objects.filter(
                parent=self._parent,
                first_name__iexact=first_name,
                last_name__iexact=last_name,
            ).exists()
            if exists:
                raise forms.ValidationError(
                    f'الطالب "{first_name} {last_name}" مسجل بالفعل في حسابك'
                )

        return cleaned


class TransferStudentForm(forms.Form):
    new_hall = forms.ModelChoiceField(
        queryset=None,
        label='القاعة الجديدة',
        widget=forms.Select(attrs={'class': 'form-select'})
    )
    reason = forms.CharField(
        label='سبب النقل',
        widget=forms.Textarea(attrs={
            'class': 'form-control',
            'rows': 2
        }),
        required=False
    )

    def __init__(self, student, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from halls.models import Hall
        self.student = student
        self.fields['new_hall'].queryset = Hall.objects.filter(
            age_group=student.age_group,
            is_active=True
        ).exclude(pk=student.hall_id)

    def clean_new_hall(self):
        hall = self.cleaned_data.get('new_hall')
        accepted, reason = hall.accepts_student(self.student)
        if not accepted:
            raise forms.ValidationError(reason)
        return hall


class StudentUpdateForm(FullNameMixin, forms.ModelForm):
    gender = forms.ChoiceField(
        choices=Student.GENDER_CHOICES, widget=forms.RadioSelect, label='النوع',
        error_messages={'required': 'اختر: ولد أم بنت'},
    )
    class Meta:
        model  = Student
        fields = [
            'first_name',
            'last_name',
            'gender',
            'date_of_birth',
            'emergency_phone',
            'memorized_surahs',
            'uses_bus',
            'bus_notes',
            'status',
            'notes',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name':  forms.TextInput(attrs={'class': 'form-control'}),
            'date_of_birth': forms.DateInput(
                attrs={'class': 'form-control', 'type': 'date'},
                format='%Y-%m-%d'
            ),
            'emergency_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'memorized_surahs': forms.CheckboxSelectMultiple(),
            'uses_bus':   forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'bus_notes':  forms.TextInput(attrs={'class': 'form-control'}),
            'status':     forms.Select(attrs={'class': 'form-select'}),
            'notes':      forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
        }
        labels = {
            'first_name':      'الاسم الأول',
            'last_name':       'اسم الرباعي',
            'date_of_birth':   'تاريخ الميلاد',
            'emergency_phone': 'رقم موبايل الطوارئ',
            'memorized_surahs': 'السور المحفوظة',
            'uses_bus':        'يشترك في الباص',
            'bus_notes':       'ملاحظات الباص',
            'status':          'الحالة',
            'notes':           'ملاحظات عامة',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date_of_birth'].input_formats = ['%Y-%m-%d']
        self.fields['memorized_surahs'].queryset   = Surah.objects.all().order_by('number')
        self._setup_full_name()

    def clean(self):
        cleaned   = super().clean()
        uses_bus  = cleaned.get('uses_bus')
        bus_notes = cleaned.get('bus_notes')

        if not uses_bus:
            cleaned['bus_notes'] = ''

        if uses_bus and not bus_notes:
            self.add_error('bus_notes', 'اكتب ملاحظات الباص أو ألغِ الاشتراك')

        return cleaned

class ParentRegisterForm(FullNameMixin, forms.ModelForm):
    full_name_min_words = 2
    full_name_label = 'اسم ولي الأمر'
    full_name_placeholder = 'مثال: عمرو محمد طوسون'
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control', 'placeholder': 'كلمة المرور'
        }),
        label='كلمة المرور'
    )
    password_confirm = forms.CharField(
        widget=forms.PasswordInput(attrs={
            'class': 'form-control', 'placeholder': 'تأكيد كلمة المرور'
        }),
        label='تأكيد كلمة المرور'
    )

    class Meta:
        model  = User
        fields = ['first_name', 'last_name', 'username', 'phone']
        widgets = {
            'first_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'الاسم الأول'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'اسم الرباعي'
            }),
            'username': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'مثال: ahmed2024',
                'autocomplete': 'username', 'dir': 'ltr',
            }),
            'phone': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '01xxxxxxxxx',
                'inputmode': 'tel', 'autocomplete': 'tel', 'dir': 'ltr',
            }),
        }
        labels = {
            'first_name': 'اسم ولي الأمر',
            'last_name':  'اسم الرباعي',
            'username':   'اسم المستخدم',
            'phone':      'رقم الهاتف',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # الهاتف مطلوب لولي الأمر: يُستخدم للتواصل ولتسجيل الدخول
        self.fields['phone'].required = True
        self._setup_full_name()

    def clean_username(self):
        username = (self.cleaned_data.get('username') or '').strip()
        if User.objects.filter(username__iexact=username).exists():
            raise forms.ValidationError('اسم المستخدم مستخدم بالفعل')
        return username

    def clean_phone(self):
        phone = _clean_optional_phone(self.cleaned_data.get('phone'))
        if not phone:
            raise forms.ValidationError('رقم الهاتف مطلوب للتواصل مع ولي الأمر')
        if User.objects.filter(phone=phone).exists():
            raise forms.ValidationError('هذا الرقم مسجل بالفعل — يبدو أنك سجلت من قبل. سجّل الدخول برقم الهاتف وأضف أبناءك من حسابك بدلاً من تسجيل جديد')
        return phone

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('password')
        p2 = cleaned.get('password_confirm')
        if p1 and p2 and p1 != p2:
            self.add_error('password_confirm', 'كلمتا المرور غير متطابقتين')
        elif p1:
            candidate = User(
                username=cleaned.get('username') or '',
                first_name=cleaned.get('first_name') or '',
                last_name=cleaned.get('last_name') or '',
            )
            try:
                validate_password(p1, user=candidate)
            except forms.ValidationError as e:
                self.add_error('password', e)
        return cleaned


class ParentStudentUpdateForm(FullNameMixin, forms.ModelForm):
    """فورم تعديل بيانات الطالب من جهة ولي الأمر — بدون حالة أو قاعة"""
    gender = forms.ChoiceField(
        choices=Student.GENDER_CHOICES, widget=forms.RadioSelect, label='النوع',
        error_messages={'required': 'اختر: ولد أم بنت'},
    )
    memorized_surahs = forms.ModelMultipleChoiceField(
        queryset=Surah.objects.all().order_by('number'),
        widget=forms.CheckboxSelectMultiple,
        required=False,
        label='السور المحفوظة'
    )

    class Meta:
        model  = Student
        fields = [
            'first_name', 'last_name', 'gender', 'date_of_birth',
            'emergency_phone', 'memorized_surahs',
            'uses_bus', 'bus_notes', 'notes',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'الاسم الأول'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': 'اسم الرباعي'
            }),
            'date_of_birth': forms.DateInput(
                attrs={'class': 'form-control', 'type': 'date'},
                format='%Y-%m-%d'
            ),
            'emergency_phone': forms.TextInput(attrs={
                'class': 'form-control', 'placeholder': '01xxxxxxxxx',
                'inputmode': 'tel', 'dir': 'ltr',
            }),
            'bus_notes': forms.TextInput(attrs={'class': 'form-control'}),
            'notes':     forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'uses_bus':  forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'first_name':      'الاسم الأول',
            'last_name':       'اسم الرباعي',
            'date_of_birth':   'تاريخ الميلاد',
            'emergency_phone': 'رقم موبايل الطوارئ',
            'uses_bus':        'يشترك في الباص',
            'bus_notes':       'ملاحظات الباص',
            'notes':           'ملاحظات عامة',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['date_of_birth'].input_formats = ['%Y-%m-%d']
        self._setup_full_name()

    def clean(self):
        cleaned   = super().clean()
        uses_bus  = cleaned.get('uses_bus')
        bus_notes = cleaned.get('bus_notes')
        if not uses_bus:
            cleaned['bus_notes'] = ''
        if uses_bus and not bus_notes:
            self.add_error('bus_notes', 'اكتب ملاحظات الباص أو ألغِ الاشتراك')
        return cleaned
