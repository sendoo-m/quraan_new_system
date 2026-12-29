(function () {
    const form = document.getElementById('studentBulkForm');
    if (!form) return;
    const checks = Array.from(document.querySelectorAll('.student-selection'));
    const masters = Array.from(document.querySelectorAll('.select-student-page'));
    const filtered = document.getElementById('allFilteredStudents');
    const count = document.getElementById('selectedStudentsCount');
    const action = document.getElementById('studentBulkAction');
    const apply = document.getElementById('applyStudentBulk');
    const allButton = document.getElementById('selectFilteredStudents');
    function selectedIds() { return new Set(checks.filter(input => input.checked).map(input => input.value)); }
    function update() {
        const selected = selectedIds();
        const total = new Set(checks.map(input => input.value));
        const allFiltered = filtered.value === '1';
        masters.forEach(input => {
            input.checked = total.size > 0 && (allFiltered || selected.size === total.size);
            input.indeterminate = !allFiltered && selected.size > 0 && selected.size < total.size;
        });
        count.textContent = allFiltered ? form.dataset.total : selected.size;
        form.hidden = !allFiltered && selected.size === 0;
        if (form.hidden) action.value = '';
        apply.disabled = !action.value || form.hidden;
        allButton.hidden = allFiltered || Number(form.dataset.total) <= selected.size;
        checks.forEach(input => input.closest('tr, .sl-mobile-card')?.classList.toggle('student-is-selected', input.checked || allFiltered));
    }
    checks.forEach(input => input.addEventListener('change', () => {
        checks.filter(other => other.value === input.value).forEach(other => { other.checked = input.checked; });
        filtered.value = '0';
        update();
    }));
    masters.forEach(input => input.addEventListener('change', () => {
        checks.forEach(other => { other.checked = input.checked; });
        filtered.value = '0';
        update();
    }));
    allButton.addEventListener('click', () => {
        filtered.value = '1';
        checks.forEach(input => { input.checked = true; });
        update();
    });
    document.getElementById('clearStudentSelection').addEventListener('click', () => {
        filtered.value = '0';
        checks.forEach(input => { input.checked = false; });
        update();
    });
    action.addEventListener('change', update);
    form.addEventListener('submit', event => {
        if ((!selectedIds().size && filtered.value !== '1') || !action.value) { event.preventDefault(); return; }
        if (['remove', 'delete'].includes(action.value)) {
            const text = action.value === 'delete'
                ? 'حذف نهائي لـ ' + count.textContent + ' طالب وسجلاتهم؟ لا يمكن التراجع عن هذا الإجراء.'
                : 'حذف ' + count.textContent + ' طالب من الكشوف؟ ستبقى سجلاتهم ويمكن استرجاعهم من المحذوفين.';
            if (!window.confirm(text)) event.preventDefault();
        }
    });
    update();
})();
