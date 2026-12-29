window.initAudioRecorder = function (root, add, uploadUrl) {
    'use strict';
    const form = root.closest('form');
    const button = root.querySelector('#recBtn');
    const fileInput = root.querySelector('#audFile');
    const status = root.querySelector('#audioStatus');
    const preview = root.querySelector('#recordingPreview');
    const retry = root.querySelector('#retryAudio');
    const discard = root.querySelector('#discardAudio');
    const progress = root.querySelector('#audProg');
    let recorder, stream, timer, previewUrl, pending, busy = false, requesting = false;
    const limit = 15 * 1024 * 1024;
    function message(text) { status.textContent = text; }
    function release() {
        clearTimeout(timer);
        if (stream) stream.getTracks().forEach(track => track.stop());
        stream = null;
    }
    function showPreview(file) {
        if (previewUrl) URL.revokeObjectURL(previewUrl);
        previewUrl = URL.createObjectURL(file);
        preview.src = previewUrl;
        preview.hidden = false;
        discard.hidden = false;
    }
    async function upload(file) {
        if (!file || busy) return;
        pending = file;
        if (!file.size || file.size > limit) {
            message('اختر تسجيلاً صالحاً لا يتجاوز 15 ميجابايت.');
            return;
        }
        busy = true;
        retry.hidden = true;
        button.disabled = fileInput.disabled = true;
        progress.style.display = 'block';
        message('جارٍ رفع الصوت...');
        try {
            const data = new FormData();
            data.append('file', file, file.name);
            const result = await new Promise((resolve, reject) => {
                const xhr = new XMLHttpRequest();
                xhr.open('POST', uploadUrl);
                xhr.setRequestHeader('X-CSRFToken', form.querySelector('[name="csrfmiddlewaretoken"]').value);
                xhr.timeout = 120000;
                progress.querySelector('div').style.width = '0%';
                xhr.upload.onprogress = event => {
                    if (event.lengthComputable) progress.querySelector('div').style.width = (event.loaded / event.total * 100) + '%';
                };
                xhr.onload = () => {
                    try {
                        const body = JSON.parse(xhr.responseText);
                        if (xhr.status === 201 && body.url) resolve(body);
                        else reject(new Error(body.error || 'تعذّر رفع الصوت.'));
                    } catch (error) { reject(new Error('تعذّر رفع الصوت؛ تأكد من تسجيل الدخول.')); }
                };
                xhr.onerror = xhr.ontimeout = () => reject(new Error('تعذّر الاتصال؛ يمكنك إعادة محاولة الرفع.'));
                xhr.send(data);
            });
            add({kind: 'audio', url: result.url, title: file.name === 'recording.webm' || file.name.startsWith('recording.') ? 'تسجيل صوتي' : file.name.replace(/\.[^.]+$/, '')});
            pending = null;
            discard.hidden = true;
            message('تم رفع الصوت. احفظ المتابعة لإظهاره للمستفيدين.');
        } catch (error) {
            retry.hidden = false;
            message(error.message);
        } finally {
            busy = false;
            button.disabled = fileInput.disabled = false;
            progress.style.display = 'none';
        }
    }
    fileInput.addEventListener('change', () => {
        const file = fileInput.files[0];
        if (file) { showPreview(file); upload(file); }
        fileInput.value = '';
    });
    retry.addEventListener('click', () => upload(pending));
    discard.addEventListener('click', () => {
        if (busy || requesting || (recorder && recorder.state === 'recording')) return;
        pending = null;
        preview.pause();
        preview.removeAttribute('src');
        preview.hidden = discard.hidden = retry.hidden = true;
        if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
        message('تم تجاهل التسجيل غير المرفوع؛ يمكنك حفظ المتابعة.');
    });
    button.addEventListener('click', async () => {
        if (recorder && recorder.state === 'recording') { recorder.stop(); return; }
        if (busy || requesting) return;
        if (!window.isSecureContext || !navigator.mediaDevices || !window.MediaRecorder) {
            message('التسجيل يحتاج اتصال HTTPS ومتصفحاً يدعم الميكروفون؛ يمكنك رفع ملف صوتي بدلاً منه.');
            return;
        }
        requesting = true;
        button.disabled = true;
        try {
            stream = await navigator.mediaDevices.getUserMedia({audio: true});
            const mime = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus'].find(type => MediaRecorder.isTypeSupported(type));
            recorder = new MediaRecorder(stream, mime ? {mimeType: mime, audioBitsPerSecond: 64000} : {});
            let chunks = [], size = 0;
            recorder.ondataavailable = event => {
                if (event.data.size) { chunks.push(event.data); size += event.data.size; }
                if (size > limit && recorder.state === 'recording') recorder.stop();
            };
            recorder.onerror = () => { release(); message('تعذّر التسجيل؛ حاول مجدداً أو ارفع ملفاً صوتياً.'); };
            recorder.onstop = () => {
                release();
                button.textContent = 'تسجيل صوتي الآن';
                fileInput.disabled = false;
                const type = recorder.mimeType || (chunks[0] && chunks[0].type) || 'audio/webm';
                const ext = type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm';
                const file = new File(chunks, 'recording.' + ext, {type});
                showPreview(file);
                upload(file);
            };
            recorder.start(1000);
            fileInput.disabled = true;
            button.textContent = 'إيقاف التسجيل ورفعه';
            message('جارٍ التسجيل... اضغط إيقاف عند الانتهاء.');
            timer = setTimeout(() => { if (recorder.state === 'recording') recorder.stop(); }, 10 * 60 * 1000);
        } catch (error) {
            release();
            message(error.name === 'NotAllowedError' ? 'اسمح بالميكروفون من إعدادات المتصفح ثم حاول مجدداً.' : 'تعذّر فتح الميكروفون؛ يمكنك رفع ملف صوتي.');
        } finally { requesting = false; button.disabled = false; }
    });
    form.addEventListener('submit', event => {
        if (busy || requesting || pending || (recorder && recorder.state === 'recording')) {
            event.preventDefault();
            message('أنهِ التسجيل وارفع الصوت قبل حفظ المتابعة.');
        }
    });
    window.addEventListener('pagehide', () => { release(); if (previewUrl) URL.revokeObjectURL(previewUrl); });
};
