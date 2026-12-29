"""Create a private SQLite snapshot and media archive for direct server upload."""
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


def main():
    root = Path(__file__).resolve().parent.parent
    output = root / 'deployment_backups'
    output.mkdir(exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    archive = output / f'deployment-data-{stamp}.zip'
    source_path = root / 'db.sqlite3'
    if not source_path.is_file():
        raise SystemExit('db.sqlite3 was not found')
    with tempfile.TemporaryDirectory() as temporary:
        snapshot = Path(temporary) / 'db.sqlite3'
        with closing(sqlite3.connect(source_path.as_uri() + '?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(snapshot)) as target:
                source.backup(target)
                if target.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise SystemExit('Database integrity check failed')
        with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as bundle:
            bundle.write(snapshot, 'db.sqlite3')
            for directory in ('media', 'private_media'):
                for file in sorted((root / directory).rglob('*')):
                    if file.is_file():
                        bundle.write(file, file.relative_to(root).as_posix())
            bundle.writestr('manifest.json', json.dumps({
                'created_utc': stamp,
                'database_sha256': hashlib.sha256(snapshot.read_bytes()).hexdigest(),
            }, indent=2))
    print(f'Private deployment archive: {archive}')
    print('Contains live data. Upload directly to the server; do not commit to GitHub.')


if __name__ == '__main__':
    main()
