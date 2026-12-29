# Updating the existing PythonAnywhere site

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
