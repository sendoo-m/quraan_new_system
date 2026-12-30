import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = 'Create and verify a consistent SQLite backup before migrations.'

    def handle(self, *args, **options):
        db = settings.DATABASES['default']
        if db['ENGINE'] != 'django.db.backends.sqlite3':
            raise CommandError('This command supports SQLite only.')
        source = Path(db['NAME']).resolve()
        folder = Path(settings.BASE_DIR) / 'deployment_backups'
        folder.mkdir(exist_ok=True)
        destination = folder / f'before_morning_{datetime.now():%Y%m%d_%H%M%S_%f}.sqlite3'
        with closing(sqlite3.connect(source.as_uri() + '?mode=ro', uri=True)) as connection:
            with closing(sqlite3.connect(destination)) as backup:
                connection.backup(backup)
                result = backup.execute('PRAGMA integrity_check').fetchone()[0]
                if result != 'ok':
                    raise CommandError('Backup integrity check failed.')
        self.stdout.write(self.style.SUCCESS(str(destination)))
