# Updating the existing PythonAnywhere site

## Shared certificate interface and expanded morning admin

The morning certificate issue table and distribution preview now use the same
templates as summer. Morning retains stage/grade/month eligibility, director
exceptions, and immutable issued copies. Issue selected students or all matching
filters; unpublished drafts can be reviewed before publication. Existing issued
records are displayed but are not overwritten by a repeated submission.

Public certificate search accepts local, +20 and 0020 phone formats, Arabic
digits, punctuation and Arabic name diacritics. Select Morning, Summer or both
programs. Search still requires at least two name words or a full phone number
and never exposes unpublished certificates. Logged-in directors see counts that
distinguish no issued certificates from hidden certificates.

`morning.0007` registers five proxy models for the morning Django admin; it does
not create new business tables or copy student data. It provides dedicated
attendance, follow-up, evaluation, certificate-template and issued-certificate
screens, alongside stage/grade targeting, batch visibility actions, student
activation/placement actions, and audit history. Morning management remains
restricted to the general manager.

The live virtualenv supplied for this site is **/home/drmgamal/.virtualenvs/quraan312**
(Python 3.12), not a `venv` directory inside the repository. Deploy using:

```bash
cd /home/drmgamal/quraan_new_system
source /home/drmgamal/.virtualenvs/quraan312/bin/activate
git pull --ff-only origin main
python -m pip install -r requirements.txt
python manage.py backup_database
python manage.py migrate --noinput
python manage.py check
python manage.py collectstatic --noinput
python manage.py certificate_status --program morning
```

Stop on errors and Reload from the Web tab after success. The read-only status
command prints counts without names or phone numbers. `NO_ISSUED_CERTIFICATES`
means certificates must be issued first. `ALL_CERTIFICATES_HIDDEN` means the
issued design or monthly batch must be published. Do not replace the live database.

## Morning certificate audiences release

This release requires `morning.0006`: two additional tables for stage/grade
audiences and immutable designs within the existing monthly batch. It does not
replace the live database or alter existing certificate records. Unlike routine
template-only updates, take the required database backup before this migration:

```bash
cd /home/drmgamal/quraan_new_system
git pull --ff-only origin main
python manage.py backup_database
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py check
```

Stop if any command fails, then Reload from the Web tab after success. In the
morning certificate designer choose the education stage and grade. Prepare all
monthly exceptions first, then issue each grade's design. Publishing a template
alone does not create student certificates. The issue screen supports name and
phone search; the public search shows only published certificates.

The existing monthly command still accepts `--template ID`. For automatic issuing
across all base morning designs, use `--all-templates --actor MANAGER_USERNAME`;
grade-specific designs take priority, and reruns do not duplicate student awards.

## Later code updates: keep the live database

After the full migration is complete, routine updates should retain the current
server database and `media/`. Do not upload an older deployment-data ZIP again.
Open the console from the **Web > Virtualenv > Start a console in this virtualenv**
link so the commands use the same Python environment as the website.

For routine updates, follow the user's preference: do not create automatic backup
archives or copies. Review `git status --short` and preserve the current database,
uploaded files and `.env`. Never use `git reset --hard` or restore the database to
resolve code conflicts. Merge any required server-specific configuration changes.

```bash
cd /home/drmgamal/quraan_new_system
git status --short
git pull --ff-only origin main
python -m pip install -r requirements.txt
python manage.py check
python manage.py migrate --noinput
python manage.py collectstatic --noinput
```

If a command fails, stop and inspect the error before proceeding. Keep `.env`,
the database, and uploaded media on the server. If settings have local changes,
preserve them before resolving the conflict; never display production secrets.
Reload the site from the Web tab after all commands succeed, then check the error
log. Run migrations for each release; the audio/permissions/page-size release adds
database tables and a setting. Attendance times use the
configured Django time zone (`Africa/Cairo` in the repository).

The attendance pages now provide individual **حضور الآن / انصراف الآن** buttons and
bulk arrival/departure buttons that save immediately. Choosing a status fills a
blank arrival time for the current day; use **حفظ الحضور** to save ordinary form
edits. Bulk departure applies only to people with a recorded present/late status.
Past staff dates retain manual time entry. Existing times remain unless manually
edited; changing a status to absent/excused clears its times on save.

YouTube embeds now send the site's origin as the HTTP referrer. A direct YouTube
link is also available when a video cannot play inside the site. Private videos,
owner restrictions on embedding, or browser/network blocking can still prevent
playback and must be checked with the affected video on the deployed site.

## Audio, bulk assignment, role permissions and page size release

This release requires `python manage.py migrate --noinput` before reopening the
site. It adds `accounts.0008` and `evaluations.0004`/`0005`; keep the live database.
Keep the database, `media/`, and `private_media/` (if present) in place during migration.
Preserve `.env` and adopt the current settings, including the role permission
middleware, pagination context processor, and `PRIVATE_MEDIA_ROOT`.

Run `python manage.py collectstatic --clear --noinput` in the correct virtualenv,
then reload. The installed Django version must match `requirements.txt`: old admin
static assets combined with newer Django templates can put Filter above the table.
The custom admin layout now keeps filters on the right on desktop and uses the
full available dashboard width. Refresh the browser after reload.

- Audio upload/recording is available in the daily follow-up media editor without
  Cloudinary. Limit: 15 MB per file; microphone recordings stop after 10 minutes.
  Microphone use requires HTTPS and the user's browser permission. Audio is saved
  under `private_media/audio/` and served through authenticated application views.
  **Do not add a public static mapping for `private_media/`.** Include this directory
  in future backups. Existing external audio/image links continue to work. Audio
  consumes the account's disk quota; remove an unwanted draft using the editor's
  discard control. Failed uploads can be retried without losing the recording.
- Students: use row checkboxes or the table-header checkbox to select students.
  A compact action bar inside the table card appears only while students are
  selected. Choose automatic assignment, activate, deactivate, or remove from lists;
  permanent deletion is available for already withdrawn students to authorized users.
  Select all filtered results to act across pages. Deletion asks for confirmation.
  Bulk assignment respects age,
  memorization and capacity, skips already placed/withdrawn students, and reports
  failures. A general supervisor can place students only into their assigned halls.
  The maximum batch is 1000 students.
  Activation requires a suitable active hall with available capacity; it does not
  bypass placement. Deactivation keeps the hall assignment. Removing from lists
  frees the seat and retains attendance, evaluations and certificates for restore.
- Settings > Site > Page size controls browsing lists/reports and model lists in
  Django admin (1–200, default 20). Dashboard previews, print/export output,
  dropdown options and bulk editing forms are intentionally not truncated.
- Settings > Role permissions adds permissions to each role; no existing default
  role privileges or per-user flags are removed. Added access covers all records
  in the selected section. A view grant never grants write access. Remove a grant
  to remove that addition only. Governance (users, settings, the matrix) and Django
  admin authentication/permissions remain separately protected.

Verify audio upload/playback in an authorized follow-up, role visibility, one bulk
assignment with known test students, configured page sizes and admin filters.
Never test destructive actions or microphone capture against real data without
the user's participation.

## Existing production data

The initial full replacement is already complete. Future releases use the code
update procedure above and keep the production database and uploaded files.
Do not extract an old deployment-data ZIP or restore Git's tracked database as
part of a routine update. Do not create backup archives unless the user asks.

References: https://docs.djangoproject.com/en/6.0/releases/6.0/
and https://help.pythonanywhere.com/pages/PythonVersions/
