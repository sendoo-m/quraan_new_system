# Updating the existing PythonAnywhere site

## Later code updates: keep the live database

After the full migration is complete, routine updates should retain the current
server database and `media/`. Do not upload an older deployment-data ZIP again.
Open the console from the **Web > Virtualenv > Start a console in this virtualenv**
link so the commands use the same Python environment as the website.

Before updating, save a consistent SQLite backup outside the checkout and back up
any server code/configuration edits. Review `git status --short`. Never use
`git reset --hard` or restore the database to resolve code conflicts.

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
log. This update does not change the database schema. Attendance times use the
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

## Initial full replacement

The project uses Django 6.0 and requires Python 3.12 or newer. The Web app
Python version and the virtualenv version must match. Confirm both before updating.

## Prepare the upload

Run `python scripts/package_deployment_data.py` locally. Upload the resulting
ZIP from `deployment_backups/` directly through PythonAnywhere Files. It contains
a consistent SQLite snapshot and all files in `media/`, including the site logo.
It does not include `.env`, passwords from configuration, or local spreadsheets.
The database itself contains private application data: never publish this archive.

## Back up the existing server first

Stop writes to the existing site during the replacement. Save the current Git
commit, WSGI file, `.env`, database, and entire `media/` directory in a separate
backup directory outside the checkout. Use SQLite's backup API for a live database,
or copy the database only after stopping all writers. Keep this backup for rollback.

The repository historically tracks `db.sqlite3` even though `.gitignore` lists it.
Back up the server database before updating code; do not discard a modified server
database to make `git pull` succeed. If the database is the only tracked modification,
after verifying the backup, use `git restore -- db.sqlite3`, then `git pull --ff-only`.
Review any other server changes before resolving them.

## Apply the update

1. Activate the site's virtualenv, using Python 3.12 or newer.
2. Update the checkout with `git pull --ff-only` after the backup described above.
3. Run `python -m pip install -r requirements.txt`.
4. Extract the uploaded archive into a temporary directory and check its contents.
   Replace the configured SQLite database with the uploaded snapshot and merge
   the uploaded `media/` into the site's media directory. This replaces the live
   records with the local snapshot; records added only on the server are not merged.
   If `DATABASE_PATH` is set, replace that database rather than an unused checkout file.
5. Keep the existing production `SECRET_KEY`; configure `.env` with `DEBUG=False`,
   the actual hostname in `ALLOWED_HOSTS`, and its HTTPS origin in
   `CSRF_TRUSTED_ORIGINS`. See `.env.example`.
6. Run:

   ```bash
   python manage.py check
   python manage.py migrate --noinput
   python manage.py collectstatic --noinput
   ```

7. In the PythonAnywhere Web tab, confirm the WSGI file imports `core.settings`,
   the correct checkout is on `sys.path`, and the selected virtualenv matches Python.
   Map `/static/` to `<project>/staticfiles/` and `/media/` to `<project>/media/`.
8. Reload the Web app. Verify login, students, attendance, certificates, logo,
   and `/favicon.ico`. Check the error log before reopening writes.

For rollback, stop writes, restore the saved code revision, production configuration,
database, media, and matching dependencies, then collect static files and reload.
Do not combine an old database with newer code without checking migration compatibility.

References: https://docs.djangoproject.com/en/6.0/releases/6.0/
and https://help.pythonanywhere.com/pages/PythonVersions/
