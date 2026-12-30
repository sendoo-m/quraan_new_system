from django import forms
from .models import User, SiteSettings
from students.models import AgeGroup, Student


class SiteSettingsForm(forms.ModelForm):
    class Meta:
        model  = SiteSettings
        fields = [
            'name', 'logo', 'address', 'phone', 'email', 'description', 'page_size',
            'allow_registration', 'auto_assign_halls',
            'summer_enabled', 'morning_enabled',
            'min_age_months', 'age_reference_date', 'max_age_limit', 'classification_last_juz',
            'attendance_start_time', 'late_threshold_minutes',
            'facebook', 'whatsapp',
            'media_cloud_name', 'media_upload_preset',
        ]
        widgets = {
            'page_size': forms.NumberInput(attrs={'class': 'form-control', 'min': 1, 'max': 200}),
            'name':        forms.TextInput(attrs={'class': 'form-control'}),
            'logo':        forms.ClearableFileInput(attrs={'class': 'form-control'}),
            'address':     forms.TextInput(attrs={'class': 'form-control'}),
            'phone':       forms.TextInput(attrs={'class': 'form-control'}),
            'email':       forms.EmailInput(attrs={'class': 'form-control'}),
            'description': forms.Textarea(attrs={'class': 'form-control', 'rows': 3}),
            'allow_registration':    forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'auto_assign_halls':     forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'classification_last_juz': forms.Select(attrs={'class': 'form-select'}),
            'min_age_months':        forms.Select(attrs={'class': 'form-select'}),
            'age_reference_date':    forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}, format='%Y-%m-%d'),
            'max_age_limit':         forms.NumberInput(attrs={'class': 'form-control'}),
            'attendance_start_time': forms.TimeInput(attrs={'class': 'form-control', 'type': 'time'}),
            'late_threshold_minutes': forms.NumberInput(attrs={'class': 'form-control'}),
            'facebook':  forms.URLInput(attrs={'class': 'form-control'}),
            'whatsapp':  forms.TextInput(attrs={'class': 'form-control'}),
            'media_cloud_name':    forms.TextInput(attrs={'class': 'form-control', 'dir': 'ltr', 'placeholder': 'مثال: dxyz123ab'}),
            'media_upload_preset': forms.TextInput(attrs={'class': 'form-control', 'dir': 'ltr', 'placeholder': 'مثال: quraan_unsigned'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # قائمة الأجزاء مع أسماء سورها حتى يختار المدير "جزء الزمر" مثلاً بالاسم
        from quran.models import Surah
        names = {}
        for s in Surah.objects.order_by('number'):
            names.setdefault(s.juz, []).append(s.name_arabic)
        choices = []
        for j in range(30, 0, -1):
            label = f'جزء {j}'
            if names.get(j):
                label += ' — ' + '، '.join(names[j][:4]) + ('…' if len(names[j]) > 4 else '')
            choices.append((j, label))
        f = self.fields['classification_last_juz']
        f.widget.choices = choices
        f.validators = []

    def clean_classification_last_juz(self):
        v = self.cleaned_data.get('classification_last_juz')
        if v is None or not 1 <= v <= 30:
            raise forms.ValidationError('اختر جزءاً من 1 إلى 30')
        return v

    def clean(self):
        cleaned = super().clean()
        min_m   = cleaned.get('min_age_months')
        max_age = cleaned.get('max_age_limit')
        if min_m is not None and max_age is not None and min_m > (max_age + 1) * 12:
            raise forms.ValidationError('الحد الأدنى للسن يجب أن يكون أقل من أو يساوي الحد الأقصى')
        return cleaned


class UserCreateForm(forms.ModelForm):
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control'}),
        label='كلمة المرور'
    )

    class Meta:
        model  = User
        fields = [
            'first_name', 'last_name', 'username', 'email', 'phone', 'role', 'is_active',
            'can_manage_users', 'can_manage_halls', 'can_manage_students',
            'can_manage_attendance', 'can_manage_evaluations', 'can_manage_settings',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name':  forms.TextInput(attrs={'class': 'form-control'}),
            'username':   forms.TextInput(attrs={'class': 'form-control'}),
            'email':      forms.EmailInput(attrs={'class': 'form-control'}),
            'phone':      forms.TextInput(attrs={'class': 'form-control'}),
            'role':       forms.Select(attrs={'class': 'form-select'}),
            'is_active':             forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_users':      forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_halls':      forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_students':   forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_attendance': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_evaluations':forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_settings':   forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'first_name': 'الاسم الأول',
            'last_name':  'اسم العائلة',
            'username':   'اسم المستخدم',
            'email':      'البريد الإلكتروني',
            'phone':      'رقم الهاتف',
            'role':       'الدور الوظيفي',
            'is_active':             'نشط',
            'can_manage_users':      'إدارة المستخدمين',
            'can_manage_halls':      'إدارة القاعات',
            'can_manage_students':   'إدارة الطلاب',
            'can_manage_attendance': 'إدارة الحضور',
            'can_manage_evaluations':'إدارة التقييمات',
            'can_manage_settings':   'إدارة الإعدادات',
        }

    def clean_username(self):
        username = self.cleaned_data.get('username')
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError('اسم المستخدم مستخدم بالفعل')
        return username

    def clean(self):
        cleaned = super().clean()
        role    = cleaned.get('role')

        if role == User.ROLE_PARENT:
            cleaned['can_manage_users']      = False
            cleaned['can_manage_halls']      = False
            cleaned['can_manage_students']   = False
            cleaned['can_manage_attendance'] = False
            cleaned['can_manage_evaluations']= False
            cleaned['can_manage_settings']   = False

        if role == User.ROLE_GENERAL_MANAGER:
            cleaned['can_manage_users']      = True
            cleaned['can_manage_halls']      = True
            cleaned['can_manage_students']   = True
            cleaned['can_manage_attendance'] = True
            cleaned['can_manage_evaluations']= True
            cleaned['can_manage_settings']   = True

        return cleaned


class UserUpdateForm(forms.ModelForm):
    class Meta:
        model  = User
        fields = [
            'first_name', 'last_name', 'username', 'email', 'phone', 'role', 'is_active',
            'can_manage_users', 'can_manage_halls', 'can_manage_students',
            'can_manage_attendance', 'can_manage_evaluations', 'can_manage_settings',
        ]
        widgets = {
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
            'last_name':  forms.TextInput(attrs={'class': 'form-control'}),
            'username':   forms.TextInput(attrs={'class': 'form-control'}),
            'email':      forms.EmailInput(attrs={'class': 'form-control'}),
            'phone':      forms.TextInput(attrs={'class': 'form-control'}),
            'role':       forms.Select(attrs={'class': 'form-select'}),
            'is_active':              forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_users':       forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_halls':       forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_students':    forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_attendance':  forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_evaluations': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'can_manage_settings':    forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'first_name': 'الاسم الأول',
            'last_name':  'اسم العائلة',
            'username':   'اسم المستخدم',
            'email':      'البريد الإلكتروني',
            'phone':      'رقم الهاتف',
            'role':       'الدور الوظيفي',
            'is_active':              'نشط',
            'can_manage_users':       'إدارة المستخدمين',
            'can_manage_halls':       'إدارة القاعات',
            'can_manage_students':    'إدارة الطلاب',
            'can_manage_attendance':  'إدارة الحضور',
            'can_manage_evaluations': 'إدارة التقييمات',
            'can_manage_settings':    'إدارة الإعدادات',
        }

    def clean_username(self):
        username = self.cleaned_data.get('username')
        qs = User.objects.filter(username=username)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError('اسم المستخدم مستخدم بالفعل')
        return username

    def clean(self):
        cleaned = super().clean()
        role    = cleaned.get('role')

        if role == User.ROLE_PARENT:
            cleaned['can_manage_users']       = False
            cleaned['can_manage_halls']       = False
            cleaned['can_manage_students']    = False
            cleaned['can_manage_attendance']  = False
            cleaned['can_manage_evaluations'] = False
            cleaned['can_manage_settings']    = False

        if role == User.ROLE_GENERAL_MANAGER:
            cleaned['can_manage_users']       = True
            cleaned['can_manage_halls']       = True
            cleaned['can_manage_students']    = True
            cleaned['can_manage_attendance']  = True
            cleaned['can_manage_evaluations'] = True
            cleaned['can_manage_settings']    = True

        return cleaned


class AgeGroupForm(forms.ModelForm):
    class Meta:
        model  = AgeGroup
        fields = ['name', 'min_age', 'max_age', 'order', 'is_active']
        widgets = {
            'name':    forms.TextInput(attrs={'class': 'form-control'}),
            'min_age': forms.NumberInput(attrs={'class': 'form-control'}),
            'max_age': forms.NumberInput(attrs={'class': 'form-control'}),
            'order':   forms.NumberInput(attrs={'class': 'form-control'}),
            'is_active': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }
        labels = {
            'name':    'اسم الفئة',
            'min_age': 'السن الأدنى',
            'max_age': 'السن الأقصى',
            'order':   'الترتيب',
            'is_active': 'نشطة',
        }

    def clean(self):
        cleaned = super().clean()
        min_age = cleaned.get('min_age')
        max_age = cleaned.get('max_age')
        if min_age is not None and max_age is not None and min_age > max_age:
            raise forms.ValidationError('السن الأدنى يجب أن يكون أقل من أو يساوي السن الأقصى')
        return cleaned


class ParentProfileForm(forms.ModelForm):
    """تعديل بيانات ولي الأمر"""
    class Meta:
        model  = User
        fields = ['first_name', 'last_name', 'phone']
        widgets = {
            'first_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'الاسم الأول'
            }),
            'last_name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'اسم العائلة'
            }),
            'phone': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': '05xxxxxxxx'
            }),
        }
        labels = {
            'first_name': 'الاسم الأول',
            'last_name':  'اسم العائلة',
            'phone':      'رقم الجوال',
        }
