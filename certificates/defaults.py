"""
الإعدادات الافتراضية لمصمم الشهادات: مواضع العناصر، الثيمات الجاهزة، والصيغ المكتوبة مسبقاً.

المواضع بالنسبة المئوية من عرض/ارتفاع الصفحة (x,y = مركز العنصر)، w = العرض %، size = حجم الخط بالـ pt.
"""
import copy

ELEMENTS = {
    # المفتاح: (الاسم المعروض، نوع العنصر)
    'logo1':  ('شعار المقرأة', 'image'),
    'logo2':  ('الشعار الثاني', 'image'),
    'top':    ('البسملة / الآية', 'text'),
    'title':  ('عنوان الشهادة', 'text'),
    'intro':  ('ما قبل الاسم', 'text'),
    'name':   ('اسم الطالب', 'text'),
    'body':   ('نص الصيغة', 'text'),
    'date':   ('التاريخ', 'text'),
    'qr':     ('رمز التحقق QR', 'qr'),
    'sig1':   ('التوقيع 1', 'sig'),
    'sig2':   ('التوقيع 2', 'sig'),
    'sig3':   ('التوقيع 3', 'sig'),
    'sig4':   ('التوقيع 4', 'sig'),
}

LAYOUT_PORTRAIT = {
    'logo1': dict(x=80, y=12, w=15, size=0,  align='center', show=True),
    'logo2': dict(x=20, y=12, w=15, size=0,  align='center', show=True),
    'top':   dict(x=50, y=8,  w=46, size=17, align='center', show=True),
    'title': dict(x=50, y=21, w=84, size=50, align='center', show=True),
    'intro': dict(x=50, y=31, w=80, size=17, align='center', show=True),
    'name':  dict(x=50, y=39, w=84, size=40, align='center', show=True),
    'body':  dict(x=50, y=53, w=78, size=16, align='center', show=True),
    'date':  dict(x=50, y=68, w=60, size=13, align='center', show=True),
    'qr':    dict(x=15, y=89, w=9,  size=7,  align='center', show=True),
    'sig1':  dict(x=76, y=81, w=26, size=13, align='center', show=True),
    'sig2':  dict(x=36, y=81, w=26, size=13, align='center', show=True),
    'sig3':  dict(x=40, y=81, w=20, size=12, align='center', show=False),
    'sig4':  dict(x=32, y=81, w=15, size=11, align='center', show=False),
}

LAYOUT_LANDSCAPE = {
    'logo1': dict(x=86, y=18, w=10, size=0,  align='center', show=True),
    'logo2': dict(x=14, y=18, w=10, size=0,  align='center', show=True),
    'top':   dict(x=50, y=10, w=40, size=17, align='center', show=True),
    'title': dict(x=50, y=24, w=60, size=50, align='center', show=True),
    'intro': dict(x=50, y=36, w=70, size=17, align='center', show=True),
    'name':  dict(x=50, y=47, w=70, size=40, align='center', show=True),
    'body':  dict(x=50, y=62, w=74, size=16, align='center', show=True),
    'date':  dict(x=50, y=74, w=40, size=13, align='center', show=True),
    'qr':    dict(x=10, y=84, w=6,  size=7,  align='center', show=True),
    'sig1':  dict(x=76, y=85, w=22, size=13, align='center', show=True),
    'sig2':  dict(x=28, y=85, w=22, size=13, align='center', show=True),
    'sig3':  dict(x=28, y=85, w=20, size=13, align='center', show=False),
    'sig4':  dict(x=28, y=85, w=16, size=12, align='center', show=False),
}


# توزيع التوقيعات أفقياً من اليمين حسب عددها: (س المركز…، العرض)
SIG_ROWS = {
    'landscape': {1: ([50], 26), 2: ([76, 28], 22), 3: ([78, 52, 26], 20), 4: ([80, 61, 42, 23], 16)},
    'portrait':  {1: ([60], 30), 2: ([76, 36], 26), 3: ([80, 58, 36], 20), 4: ([82, 65, 48, 31], 15)},
}


def default_layout():
    return {'portrait': copy.deepcopy(LAYOUT_PORTRAIT), 'landscape': copy.deepcopy(LAYOUT_LANDSCAPE)}


FONTS = [
    ('Amiri', 'أميري — نسخ كلاسيكي'),
    ('Aref Ruqaa', 'عارف رقعة — خط يدوي'),
    ('Reem Kufi', 'ريم كوفي — كوفي حديث'),
    ('Noto Naskh Arabic', 'نوتو نسخ'),
    ('Lateef', 'لطيف — نسخ مريح'),
    ('Cairo', 'القاهرة — حديث'),
    ('Tajawal', 'تجوال — حديث نظيف'),
    ('Marhey', 'مرحي — مرح للأطفال'),
]

FRAMES = [
    ('islamic', 'زخرفة إسلامية'),
    ('classic', 'إطار مزدوج كلاسيكي'),
    ('corners', 'زوايا مزخرفة'),
    ('ribbon', 'شريط جانبي'),
    ('kids', 'نجوم مرحة للأطفال'),
    ('none', 'بدون إطار'),
]

# ثيمات جاهزة: نقطة بداية يعدّل عليها المصمم
THEMES = {
    'gold':    dict(label='ذهبي ملكي', bg_color='#fffaf0', accent_color='#b8902a', text_color='#3b2f16', name_color='#0b5d4b',
                    frame='islamic', font_title='Aref Ruqaa', font_body='Amiri'),
    'emerald': dict(label='زمردي', bg_color='#f3fbf8', accent_color='#0f766e', text_color='#12312c', name_color='#b8902a',
                    frame='classic', font_title='Reem Kufi', font_body='Amiri'),
    'royal':   dict(label='أزرق ملكي', bg_color='#f6f8ff', accent_color='#1e3a8a', text_color='#1e293b', name_color='#b8902a',
                    frame='corners', font_title='Aref Ruqaa', font_body='Noto Naskh Arabic'),
    'night':   dict(label='ليلي فاخر', bg_color='#0b2a2b', accent_color='#e0b84f', text_color='#f5ecd2', name_color='#f0cf62',
                    frame='islamic', font_title='Aref Ruqaa', font_body='Amiri'),
    'kids':    dict(label='مرح للأطفال', bg_color='#fffdf5', accent_color='#f59e0b', text_color='#334155', name_color='#db2777',
                    frame='kids', font_title='Marhey', font_body='Cairo'),
    'minimal': dict(label='بسيط أنيق', bg_color='#ffffff', accent_color='#334155', text_color='#1f2937', name_color='#0f766e',
                    frame='ribbon', font_title='Reem Kufi', font_body='Tajawal'),
}

# الرموز المتاحة في الصيغ
PLACEHOLDERS = [
    ('{الاسم}', 'اسم الطالب'),
    ('{الحفظ}', 'مقدار الحفظ — يُحسب من السور المحفوظة ويمكن تعديله'),
    ('{القاعة}', 'اسم القاعة'),
    ('{المقرأة}', 'اسم المقرأة'),
    ('{التاريخ}', 'تاريخ الإصدار'),
    ('{العام}', 'العام الميلادي'),
    ('{العام_الهجري}', 'العام الهجري'),
    ('{مذكر|مؤنث}', 'كلمة تتغير حسب الطالب/الطالبة، مثل {أتمّ|أتمّت} أو {ه|ها}'),
]

# صيغ جاهزة: (العنوان، ما قبل الاسم، ما بعد الاسم)
BUILTIN_WORDINGS = [
    ('تقدير لإتمام الحفظ',
     'تتشرف إدارة {المقرأة} بمنح {الطالب|الطالبة}',
     'شهادة تقدير {لإتمامه|لإتمامها} حفظ {الحفظ} بفضل الله تعالى، ضمن حلقات {القاعة}. '
     'نسأل الله أن {يجعله|يجعلها} من أهل القرآن الذين هم أهل الله وخاصته.'),
    ('من أهل القرآن',
     'تشهد إدارة {المقرأة} بأن {الطالب|الطالبة}',
     'قد {أتمّ|أتمّت} بحمد الله حفظ {الحفظ}، وذلك في {القاعة} للعام {العام} م. '
     'جعل الله القرآن ربيع {قلبه|قلبها} ونور {صدره|صدرها}، ورزق {والديه|والديها} تاج الوقار.'),
    ('بطل القرآن الصغير',
     'إلى {بطلنا الصغير|بطلتنا الصغيرة}',
     'هنيئاً لك! لقد {حفظت|حفظتِ} {الحفظ} بهمّة عالية وصبر جميل، {فكنتَ|فكنتِ} خير قدوة لأصحابك في {القاعة}. '
     'نحن فخورون بك، {واصل|واصلي} رحلتك مع القرآن.'),
    ('﴿ورتل القرآن ترتيلاً﴾',
     'تقديراً لجهود {الطالب|الطالبة}',
     'في حفظ {الحفظ} و{مواظبته|مواظبتها} على حلقات {القاعة}، تمنح{ه|ها} إدارة {المقرأة} هذه الشهادة، '
     'سائلين الله أن يبارك في {حفظه|حفظها} ويرفع {قدره|قدرها} بالقرآن في الدنيا والآخرة.'),
    ('خاتم القرآن الكريم',
     'بكل الفخر والاعتزاز تهنئ إدارة {المقرأة} {الحافظ|الحافظة} لكتاب الله',
     'بمناسبة {ختمه|ختمها} القرآن الكريم كاملاً حفظاً، ﴿وَإِنَّهُ لَذِكْرٌ لَّكَ وَلِقَوْمِكَ﴾، '
     'جعله الله حجةً {له|لها} وشفيعاً يوم القيامة.'),
    ('شهادة تفوق',
     'تمنح إدارة {المقرأة} شهادة التفوق {للطالب المتميز|للطالبة المتميزة}',
     '{لتميزه|لتميزها} في حفظ {الحفظ} وإتقان التلاوة والتجويد في {القاعة}، '
     'مع تمنياتنا {له|لها} بدوام التوفيق والنجاح.'),
    ('شهادة مشاركة',
     'تشهد إدارة {المقرأة} بمشاركة {الطالب|الطالبة}',
     'في البرنامج الصيفي لتحفيظ القرآن الكريم للعام {العام_الهجري} هـ ضمن {القاعة}، '
     'وقد {حفظ|حفظت} خلاله {الحفظ}. بارك الله في {جهده|جهدها}.'),
    ('دار القرآن — للكبار',
     'تتقدم إدارة {المقرأة} بخالص التهنئة إلى {الأخ الكريم|الأخت الكريمة}',
     'بمناسبة إتمام حفظ {الحفظ} ضمن {القاعة}، سائلين الله أن يجعل القرآن العظيم ربيع {قلبه|قلبها} '
     'وأن يرفع {درجته|درجتها} في عليين.'),
]

# رابط Google Fonts لكل خطوط الشهادة (يُحمَّل في صفحات الشهادات فقط)
FONTS_URL = ('https://fonts.googleapis.com/css2?' + '&'.join(
    'family=' + f[0].replace(' ', '+') + ':wght@400;700' for f in FONTS
) + '&display=swap').replace('family=Reem+Kufi:wght@400;700', 'family=Reem+Kufi:wght@400..700') \
    .replace('family=Marhey:wght@400;700', 'family=Marhey:wght@300..700') \
    .replace('family=Cairo:wght@400;700', 'family=Cairo:wght@400..800')

TEXT_KEYS = ['top', 'title', 'intro', 'name', 'body', 'date']
