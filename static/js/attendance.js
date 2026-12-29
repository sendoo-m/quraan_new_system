(function () {
    'use strict';
    document.querySelectorAll('form[data-auto-attendance]').forEach(function (form) {
        const automatic = form.dataset.autoAttendance === 'true';
        const isStaff = form.id === 'staffAttForm';
        const arrivalKey = isStaff ? 'check_in' : 'arrival_time';
        const departureKey = isStaff ? 'check_out' : 'departure_time';
        const start = performance.now();
        const serverTime = Date.parse(form.dataset.serverNow);
        const formatter = new Intl.DateTimeFormat('en-GB', {
            timeZone: form.dataset.timezone, hour: '2-digit', minute: '2-digit', hour12: false
        });
        const now = () => formatter.format(new Date(serverTime + performance.now() - start));
        const fields = name => Array.from(form.querySelectorAll('[name="' + name + '"]'));
        const value = name => fields(name).map(input => input.value).find(Boolean) || '';
        function setValue(name, next) {
            fields(name).forEach(input => { input.value = next; });
        }
        const rows = Array.from(form.querySelectorAll('.student-row, .status-row'));
        const ids = new Set(rows.map(row => row.dataset.id));

        // Desktop and mobile radio groups must remain independently checked.
        // Submit one canonical status per student, synchronized by the page controls.
        if (!isStaff) {
            rows.forEach((row, index) => {
                row.querySelectorAll('input[type="radio"]').forEach(input => {
                    input.name = 'display_status_' + row.dataset.id + '_' + index;
                    input.checked = input.defaultChecked;
                });
            });
            ids.forEach(id => {
                const input = document.createElement('input');
                input.type = 'hidden';
                input.name = 'status_' + id;
                form.appendChild(input);
            });
        }

        function syncStatus(id) {
            const row = rows.find(item => item.dataset.id === id);
            const control = row.querySelector(isStaff ? '.status-select' : 'input[type="radio"]:checked');
            if (!control) return;
            if (!isStaff) setValue('status_' + id, control.value);
            if (automatic && ['present', 'late'].includes(control.value)) {
                setValue(arrivalKey + '_' + id, value(arrivalKey + '_' + id) || now());
            } else if (['absent', 'excused'].includes(control.value)) {
                setValue(arrivalKey + '_' + id, '');
                setValue(departureKey + '_' + id, '');
            }
        }

        // Synchronize edited times and notes across responsive copies as well.
        form.addEventListener('input', event => {
            if (event.target.matches('input[type="time"], input[type="text"]')) {
                setValue(event.target.name, event.target.value);
            }
        });
        form.addEventListener('change', event => {
            if (event.target.matches('.status-select, input[type="radio"]')) {
                syncStatus(event.target.closest('[data-id]').dataset.id);
            }
        });
        form.addEventListener('click', event => {
            const pill = event.target.closest('.status-pill');
            if (pill) syncStatus(pill.closest('[data-id]').dataset.id);
            if (event.target.closest('#markAllPresent, #markAllAbsent, #clearAll')) {
                ids.forEach(syncStatus);
            }
        });
        form.addEventListener('submit', () => {
            if (!isStaff) {
                ids.forEach(id => {
                    const checked = rows.find(row => row.dataset.id === id).querySelector('input[type="radio"]:checked');
                    if (checked) setValue('status_' + id, checked.value);
                });
            }
        });

        if (automatic) {
            rows.forEach(row => {
                const id = row.dataset.id;
                [[arrivalKey, 'arrive', 'حضور الآن'], [departureKey, 'depart', 'انصراف الآن']].forEach(([key, action, label]) => {
                    const input = row.querySelector('[name="' + key + '_' + id + '"]');
                    if (!input) return;
                    const button = document.createElement('button');
                    button.type = 'submit';
                    button.name = 'attendance_action';
                    button.value = action + ':' + id;
                    button.className = 'btn btn-sm btn-outline-' + (action === 'arrive' ? 'success' : 'primary') + ' mt-1';
                    button.textContent = label;
                    input.insertAdjacentElement('afterend', button);
                });
            });
        }
    });
})();
