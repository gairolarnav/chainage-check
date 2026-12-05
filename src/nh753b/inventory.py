"""Local, content-addressed source inventory."""

import hashlib
import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path

FORMATS = {".pdf", ".xlsx", ".pptx", ".kmz"}
REVISION = re.compile(r"(?<![a-z0-9])R\d+(?![a-z0-9])", re.IGNORECASE)


def raise_walk_error(error: OSError) -> None:
    raise error


def source_files(root: Path):
    for folder, dirs, names in os.walk(root, onerror=raise_walk_error):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(names):
            path = Path(folder, name)
            if name.startswith((".", "~$")) or path.suffix.lower() not in FORMATS:
                continue
            if not path.is_symlink() and path.is_file():
                yield path


def ingest(root: Path, database: Path) -> dict[str, int]:
    root = root.resolve()
    database = database.resolve()
    if not root.is_dir():
        raise ValueError(f"Input directory does not exist: {root}")
    if database.is_relative_to(root):
        raise ValueError("Place the inventory database outside the source directory")
    database.parent.mkdir(parents=True, exist_ok=True)
    scanned = added = 0
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("""CREATE TABLE IF NOT EXISTS source_revision (
            path TEXT NOT NULL, sha256 TEXT NOT NULL, format TEXT NOT NULL,
            revision TEXT, size_bytes INTEGER NOT NULL, PRIMARY KEY(path, sha256)
        )""")
        connection.execute("BEGIN IMMEDIATE")
        for path in source_files(root):
            with path.open("rb") as stream:
                before = os.fstat(stream.fileno())
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                after = path.stat()
            if (before.st_ino, before.st_size, before.st_mtime_ns) != (
                after.st_ino, after.st_size, after.st_mtime_ns
            ):
                raise OSError(f"Source changed during hashing: {path}")
            label = REVISION.search(path.stem)
            cursor = connection.execute(
                """INSERT INTO source_revision VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(path, sha256) DO NOTHING""",
                (path.relative_to(root).as_posix(), digest, path.suffix[1:].lower(),
                 label.group().upper() if label else None, before.st_size),
            )
            added += cursor.rowcount
            scanned += 1
        total = connection.execute("SELECT count(*) FROM source_revision").fetchone()[0]
    return {"scanned": scanned, "added": added, "total_revisions": total}
