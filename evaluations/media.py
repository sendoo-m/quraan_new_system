"""
روابط الوسائط: التعرف على يوتيوب و Google Drive، وقراءة/حفظ عناصر الوسائط من النموذج.
"""
import re

from django.db import transaction

# القرّاء — المفتاح: (الاسم المعروض، مجلد everyayah.com)
RECITERS = {
    'husary_muallim':  ('الحصري — المصحف المعلم (مع ترديد الأطفال)', 'Husary_Muallim_128kbps'),
    'minshawy_teacher': ('المنشاوي — المصحف المعلم', 'Minshawy_Teacher_128kbps'),
    'husary':          ('الحصري — مرتل', 'Husary_128kbps'),
    'alafasy':         ('مشاري العفاسي', 'Alafasy_128kbps'),
    'abdulbasit':      ('عبد الباسط — مرتل', 'Abdul_Basit_Murattal_192kbps'),
}

_YT = re.compile(r'(?:youtube\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/)|youtu\.be/)([A-Za-z0-9_-]{11})')
_DRIVE = re.compile(r'drive\.google\.com/(?:file/d/|open\?id=|uc\?(?:.*&)?id=|thumbnail\?id=)([A-Za-z0-9_-]{20,})')


def youtube_id(url):
    m = _YT.search(url or '')
    return m.group(1) if m else None


def drive_id(url):
    m = _DRIVE.search(url or '')
    return m.group(1) if m else None


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def parse_media(post, user=None):
    """
    يقرأ media_kind[] / media_url[] / media_title[] / media_surah[] / media_from[] / media_to[] / media_reciter[]
    ويرجع (العناصر الصالحة، الأخطاء).
    """
    from quran.models import Surah
    from .models import FollowUpMedia

    keys = ['kind', 'url', 'title', 'surah', 'from', 'to', 'reciter']
    cols = {k: post.getlist(f'media_{k}') for k in keys}
    n = len(cols['kind'])
    items, errors = [], []
    for i in range(min(n, 30)):
        get = lambda k: (cols[k][i] if i < len(cols[k]) else '').strip()
        kind, url, title = get('kind'), get('url'), get('title')[:150]
        if kind == FollowUpMedia.KIND_YOUTUBE:
            vid = youtube_id(url)
            if not vid:
                errors.append(f'رابط يوتيوب غير صحيح: {url[:60]}')
                continue
            items.append(dict(kind=kind, url=f'https://www.youtube.com/watch?v={vid}', title=title))
        elif kind in (FollowUpMedia.KIND_IMAGE, FollowUpMedia.KIND_AUDIO):
            if kind == FollowUpMedia.KIND_AUDIO and url.startswith('/evaluations/audio/'):
                from django.urls import resolve, Resolver404
                from .audio import can_access_upload
                from .models import AudioUpload
                try:
                    match = resolve(url)
                    record = AudioUpload.objects.filter(pk=match.kwargs.get('pk')).first() if match.view_name == 'evaluations:audio' else None
                except (Resolver404, ValueError):
                    record = None
                if not record or not user or not can_access_upload(user, record):
                    errors.append('التسجيل الصوتي غير موجود أو غير مسموح لك باستخدامه')
                    continue
                items.append(dict(kind=kind, url=url, title=title))
                continue
            if not url.startswith('https://'):
                errors.append(f'الرابط يجب أن يبدأ بـ https:// — {url[:60]}')
                continue
            items.append(dict(kind=kind, url=url[:500], title=title))
        elif kind == FollowUpMedia.KIND_RECITATION:
            surah = Surah.objects.filter(number=_int(get('surah'))).first()
            if not surah:
                errors.append('اختر السورة للتلاوة')
                continue
            a, b = _int(get('from')) or 1, _int(get('to')) or surah.total_verses
            a, b = max(1, min(a, surah.total_verses)), max(1, min(b, surah.total_verses))
            if a > b:
                a, b = b, a
            reciter = get('reciter') if get('reciter') in RECITERS else 'husary_muallim'
            items.append(dict(kind=kind, surah_number=surah.number, ayah_from=a, ayah_to=b,
                              reciter=reciter, title=title))
    return items, errors


@transaction.atomic
def save_media(followup, items):
    followup.media.all().delete()
    for i, it in enumerate(items):
        followup.media.create(order=i, **it)


def editor_context(followup=None):
    """بيانات محرر الوسائط في صفحات إضافة/تعديل المتابعة"""
    import json
    from accounts.models import SiteSettings
    from quran.models import Surah
    items = []
    if followup and followup.pk:
        for m in followup.media.all():
            items.append(dict(kind=m.kind, url=m.url, title=m.title, surah=m.surah_number or '',
                              **{'from': m.ayah_from or '', 'to': m.ayah_to or ''}, reciter=m.reciter))
    st = SiteSettings.get_settings()
    return {
        'media_json': json.dumps(items, ensure_ascii=False).replace('<', '\\u003c'),
        'surahs_json': json.dumps([[s.number, s.name_arabic, s.total_verses]
                                   for s in Surah.objects.order_by('-number')], ensure_ascii=False),
        'reciters': [(k, v[0]) for k, v in RECITERS.items()],
        'cloud_name': st.media_cloud_name,
        'upload_preset': st.media_upload_preset,
    }
