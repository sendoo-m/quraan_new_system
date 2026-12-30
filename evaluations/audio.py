"""Authenticated upload and playback of teacher recordings."""
from pathlib import Path
import uuid

from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST, require_safe

from accounts.permissions import user_can_access_hall
from .models import AudioUpload, FollowUpMedia

MAX_AUDIO_SIZE = 15 * 1024 * 1024


def can_upload_audio(user):
    from accounts.role_permissions import has_extra_permission
    return user.is_authenticated and (
        user.is_general_manager or user.is_general_supervisor or user.is_hall_supervisor
        or user.is_teacher or has_extra_permission(user, 'evaluations', 'add')
        or has_extra_permission(user, 'evaluations', 'change'))


@login_required
@require_POST
def upload_audio(request):
    if getattr(request, 'program_code', 'summer') == 'morning':
        from morning.services import enabled, teacher_or_manager
        teacher_or_manager(request.user)
        enabled('morning')
    if not can_upload_audio(request.user):
        return JsonResponse({'error': 'ليس لديك صلاحية رفع الصوتيات'}, status=403)
    upload = request.FILES.get('file')
    if not upload or not 0 < upload.size <= MAX_AUDIO_SIZE:
        return JsonResponse({'error': 'اختر ملفاً صوتياً لا يتجاوز 15 ميجابايت'}, status=400)
    extension = Path(upload.name).suffix.lower()
    header = upload.read(32)
    upload.seek(0)
    allowed = {
        '.mp3': ('audio/mpeg', header.startswith(b'ID3') or (len(header) > 1 and header[0] == 255 and header[1] & 224 == 224)),
        '.wav': ('audio/wav', header.startswith(b'RIFF') and header[8:12] == b'WAVE'),
        '.ogg': ('audio/ogg', header.startswith(b'OggS')),
        '.webm': ('audio/webm', header.startswith(b'\x1aE\xdf\xa3')),
        '.m4a': ('audio/mp4', header[4:8] == b'ftyp'),
        '.mp4': ('audio/mp4', header[4:8] == b'ftyp'),
        '.aac': ('audio/aac', len(header) > 1 and header[0] == 255 and header[1] & 246 == 240),
        '.flac': ('audio/flac', header.startswith(b'fLaC')),
    }
    mime, valid = allowed.get(extension, ('', False))
    if not valid:
        return JsonResponse({'error': 'صيغة الصوت غير صالحة. استخدم MP3 أو WAV أو M4A أو WEBM أو OGG.'}, status=400)
    record = AudioUpload(owner=request.user, content_type=mime)
    record.file.save(f'{uuid.uuid4().hex}{extension}', upload, save=False)
    try:
        record.save()
    except Exception:
        record.file.delete(save=False)
        raise
    return JsonResponse({'url': reverse('evaluations:audio', args=[record.pk])}, status=201)


def can_access_upload(user, record):
    if not user or not user.is_authenticated:
        return False
    if record.program_id == 'morning':
        if user.is_general_manager:
            return True
        if not (user.is_teacher or user.is_parent):
            return False
        if user.is_teacher and user.pk == record.owner_id:
            return True
        url = reverse('evaluations:audio', args=[record.pk])
        from morning.models import PlacementLog
        from django.db.models import Q
        for media in FollowUpMedia.objects.filter(kind='audio', url=url, followup__program_id='morning').select_related('followup__hall'):
            if user.is_teacher and media.followup.hall.teacher_id == user.pk:
                return True
            if user.is_parent and PlacementLog.objects.filter(enrollment__student__parent=user,
                enrollment__program_id='morning', hall=media.followup.hall,
                starts_on__lte=media.followup.date).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=media.followup.date)).exists():
                return True
        return False
    if user.pk == record.owner_id or user.is_general_manager:
        return True
    url = reverse('evaluations:audio', args=[record.pk])
    for media in FollowUpMedia.objects.filter(kind='audio', url=url).select_related('followup__hall'):
        hall = media.followup.hall
        from accounts.role_permissions import has_extra_permission
        if has_extra_permission(user, 'evaluations', 'view'):
            return True
        if user.is_parent:
            if hall.students.filter(parent=user, status='active').exists():
                return True
        elif user_can_access_hall(user, hall, resource='evaluations'):
            return True
    return False


@login_required
@require_safe
def audio_file(request, pk):
    record = get_object_or_404(AudioUpload.all_objects, pk=pk)
    if not can_access_upload(request.user, record):
        raise Http404
    try:
        size = record.file.size
    except FileNotFoundError:
        raise Http404
    range_header = request.headers.get('Range')
    if range_header:
        import re
        match = re.fullmatch(r'bytes=(\d*)-(\d*)', range_header)
        try:
            if not match or not any(match.groups()):
                raise ValueError
            start, end = match.groups()
            if start:
                start, end = int(start), min(int(end), size - 1) if end else size - 1
            else:
                start, end = max(0, size - int(end)), size - 1
            if start >= size or end < start:
                raise ValueError
        except ValueError:
            response = HttpResponse(status=416)
            response['Content-Range'] = f'bytes */{size}'
            response['Cache-Control'] = 'private, no-store'
            return response
        def blocks():
            with record.file.open('rb') as source:
                source.seek(start)
                remaining = end - start + 1
                while remaining:
                    block = source.read(min(65536, remaining))
                    if not block:
                        break
                    remaining -= len(block)
                    yield block
        response = (HttpResponse(content_type=record.content_type) if request.method == 'HEAD'
                    else StreamingHttpResponse(blocks(), content_type=record.content_type))
        response.status_code = 206
        response['Content-Range'] = f'bytes {start}-{end}/{size}'
        response['Content-Length'] = end - start + 1
    elif request.method == 'HEAD':
        response = HttpResponse(content_type=record.content_type)
        response['Content-Length'] = size
    else:
        response = FileResponse(record.file.open('rb'), content_type=record.content_type)
    response['Accept-Ranges'] = 'bytes'
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    return response
