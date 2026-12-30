(() => {
  'use strict';
  const form = document.getElementById('morningRegistration');
  if (!form) return;
  const stage = form.elements.stage, grade = form.elements.grade;
  const curriculum = document.getElementById('curriculumPreview');
  const stages = JSON.parse(document.getElementById('morningGradeStages').textContent);
  let requestNumber = 0;
  const selectedText = field => field.value ? field.selectedOptions[0]?.textContent || '—' : '—';
  const setText = (id, text) => { document.getElementById(id).textContent = text || '—'; };
  function summary() {
    setText('registrationName', [form.elements.first_name.value, form.elements.last_name.value].filter(Boolean).join(' '));
    setText('registrationStage', selectedText(stage));
    setText('registrationGrade', selectedText(grade));
    const track = form.querySelector('input[name="track"]:checked');
    setText('registrationTrack', track?.closest('label').querySelector('strong').textContent);
  }
  async function loadCurriculum() {
    const sequence = ++requestNumber;
    if (!grade.value) {
      curriculum.textContent = 'اختر الصف لعرض المنهج المقرر.';
      curriculum.removeAttribute('aria-busy');
      return;
    }
    curriculum.textContent = 'جارٍ تحميل المنهج المقرر…';
    curriculum.setAttribute('aria-busy', 'true');
    try {
      const response = await fetch(form.dataset.curriculumUrl + '?grade=' + encodeURIComponent(grade.value));
      if (!response.ok) throw new Error('Curriculum request failed');
      const data = await response.json();
      if (sequence === requestNumber) curriculum.textContent = data.text || 'لم يحدد منهج هذا الصف بعد.';
    } catch (_) {
      if (sequence === requestNumber) curriculum.textContent = 'تعذر تحميل المنهج. أعد اختيار الصف للمحاولة مرة أخرى.';
    } finally {
      if (sequence === requestNumber) curriculum.removeAttribute('aria-busy');
    }
  }
  function filterGrades() {
    if (!grade.disabled) {
      for (const option of grade.options) {
        if (!option.value) continue;
        option.hidden = stages[option.value] !== stage.value;
        option.disabled = option.hidden;
      }
      if (grade.selectedOptions[0]?.hidden) grade.value = '';
    }
    summary();
    loadCurriculum();
  }
  form.addEventListener('input', summary);
  form.addEventListener('change', summary);
  stage.addEventListener('change', filterGrades);
  grade.addEventListener('change', loadCurriculum);
  filterGrades();
})();
