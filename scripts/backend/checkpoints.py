"""Durable collector checkpoints in PostgreSQL.

One PostgreSQL database follows exactly one cumulative SQLite lineage. Every successful
publication stores the exact SQLite bytes that were imported, in the same transaction. A later run
restores the newest stored checkpoint, verifies its digest, lineage and run history, and continues
from it. GitHub artifacts are only a secondary copy.
"""

import gzip
import hashlib
import shutil
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.monitor.access import instant

from .importer import checkpoint_lineage, import_checkpoint, validate_history

KEEP = 7
MAX_CHECKPOINT = 512 * 1024**2


class CheckpointError(RuntimeError):
    pass


def stamp(path: Path, lineage: str):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS checkpoint_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        existing = db.execute("SELECT value FROM checkpoint_meta WHERE key='lineage'").fetchone()
        if existing and existing[0] != lineage:
            raise CheckpointError("The SQLite file already belongs to another lineage")
        db.execute("INSERT OR IGNORE INTO checkpoint_meta VALUES ('lineage',?)", (lineage,))


def lineage(conn):
    row = conn.execute(
        """SELECT lineage_id::text,baseline_digest,baseline_source,baseline_last_run,created_at
           FROM monitor.collector_lineage"""
    ).fetchone()
    return (
        dict(zip(("lineage", "baseline_digest", "baseline_source", "baseline_last_run", "created_at"), row))
        if row
        else None
    )


def store_checkpoint(conn, store, digest, runs, production_run=None, keep=KEEP):
    """Call inside the import transaction. Older blobs are pruned; their metadata stays."""
    raw = getattr(store, "checkpoint_bytes", None)
    if raw is None or hashlib.sha256(raw).hexdigest() != digest:
        raise CheckpointError("Checkpoint bytes do not match the imported digest")
    stamped = checkpoint_lineage(store.db)
    if not stamped:
        raise CheckpointError("Only a stamped lineage can be stored as a production checkpoint")
    packed = gzip.compress(raw, compresslevel=6, mtime=0)
    conn.execute(
        """INSERT INTO monitor.collector_checkpoint
           (lineage_id,digest,last_run,byte_count,compressed,compressed_sha256,production_run)
           VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(digest) DO NOTHING""",
        (stamped, digest, max(runs), len(raw), packed, hashlib.sha256(packed).hexdigest(), production_run),
    )
    conn.execute(
        """UPDATE monitor.collector_checkpoint SET compressed=NULL WHERE compressed IS NOT NULL
           AND sequence NOT IN (SELECT sequence FROM monitor.collector_checkpoint
                                WHERE compressed IS NOT NULL ORDER BY sequence DESC LIMIT %s)""",
        (max(1, keep),),
    )
    return {"checkpoint": digest, "checkpoint_bytes": len(raw), "checkpoint_compressed": len(packed)}


def latest(conn):
    return conn.execute(
        """SELECT sequence,lineage_id::text,digest,last_run,byte_count,compressed,compressed_sha256
           FROM monitor.collector_checkpoint WHERE compressed IS NOT NULL ORDER BY sequence DESC LIMIT 1"""
    ).fetchone()


def verify_file(conn, path: Path, expected_lineage: str):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise CheckpointError("SQLite integrity check failed")
        if checkpoint_lineage(db) != expected_lineage:
            raise CheckpointError("Checkpoint lineage differs from the database lineage")
        runs = validate_history(conn, db)
    published = conn.execute("SELECT max(run_id) FROM monitor.collection_run").fetchone()[0]
    if published is not None and max(runs, default=None) != published:
        raise CheckpointError("The stored checkpoint does not contain the newest published run")
    return runs


def restore(conn, dest: Path, allow_initialize=False):
    """Write the newest verified checkpoint to ``dest``. Never silently start a new history."""
    dest = Path(dest)
    if dest.exists():
        raise CheckpointError("Restore target already exists")
    info = lineage(conn)
    runs = conn.execute("SELECT count(*) FROM monitor.collection_run").fetchone()[0]
    if not info:
        if runs:
            raise CheckpointError(
                "The database has published runs but no lineage. Bootstrap from the matching checkpoint."
            )
        if not allow_initialize:
            raise CheckpointError("Empty database. Bootstrap a baseline or initialize explicitly.")
        new = str(uuid.uuid4())
        with closing(sqlite3.connect(dest)):
            pass
        stamp(dest, new)
        return {"initialized": True, "lineage": new}
    row = latest(conn)
    if not row:
        raise CheckpointError("The lineage exists but no stored checkpoint is available")
    _, stored_lineage, digest, last_run, size, packed, packed_digest = row
    if stored_lineage != info["lineage"]:
        raise CheckpointError("Stored checkpoint belongs to another lineage")
    packed = bytes(packed)
    if hashlib.sha256(packed).hexdigest() != packed_digest:
        raise CheckpointError("Compressed checkpoint digest mismatch")
    raw = gzip.decompress(packed)
    if len(raw) != size or len(raw) > MAX_CHECKPOINT or hashlib.sha256(raw).hexdigest() != digest:
        raise CheckpointError("Checkpoint digest mismatch")
    dest.write_bytes(raw)
    try:
        verify_file(conn, dest, info["lineage"])
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    return {"initialized": False, "lineage": info["lineage"], "digest": digest, "last_run": last_run}


def bootstrap(conn, source: Path, label: str, keep=KEEP):
    """Fork a trusted measurement checkpoint into a new production lineage.

    The source file is never modified. Its digest is recorded as provenance. The new lineage diverges
    from the source after this point, and the source lineage can no longer be imported here.
    """
    if lineage(conn):
        raise CheckpointError("The database already has a production lineage")
    if not label.strip() or len(label) > 200:
        raise CheckpointError("Describe the baseline source in at most 200 characters")
    with TemporaryDirectory() as td:
        copy = Path(td) / "baseline.sqlite"
        with open(source, "rb") as f:
            # Provenance is the digest of the file as delivered, e.g. the downloaded artifact.
            source_digest = hashlib.file_digest(f, "sha256").hexdigest()
        with closing(sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)) as src:
            if checkpoint_lineage(src):
                raise CheckpointError("The source already belongs to a production lineage")
            if src.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise CheckpointError("SQLite integrity check failed")
            with closing(sqlite3.connect(copy)) as dst:
                src.backup(dst)
        new = str(uuid.uuid4())
        stamp(copy, new)

        def after(conn, store, digest, runs):
            conn.execute(
                """INSERT INTO monitor.collector_lineage(lineage_id,baseline_digest,baseline_source,baseline_last_run)
                   VALUES (%s,%s,%s,%s)""",
                (new, source_digest, label.strip(), max(runs)),
            )
            configured = configure_baseline(conn)
            return {**store_checkpoint(conn, store, digest, runs, keep=keep), "configured": configured}

        result = import_checkpoint(conn, copy, after=after)
        if result.get("already_imported"):
            raise CheckpointError("This exact stamped checkpoint was already imported")
    return {"lineage": new, "baseline_digest": source_digest, **result}


def recover(conn, source: Path, keep=KEEP):
    """Disaster recovery: load an exported checkpoint of this lineage into a new, empty database.

    The file keeps its lineage, so the restored database continues the same history. User accounts,
    watches and notification history are not in the checkpoint and come from a database backup.
    """
    if lineage(conn) or conn.execute("SELECT 1 FROM monitor.collection_run LIMIT 1").fetchone():
        raise CheckpointError("Recovery requires an empty database")
    with closing(sqlite3.connect(Path(source).resolve().as_uri() + "?mode=ro", uri=True)) as src:
        stamped = checkpoint_lineage(src)
    if not stamped:
        raise CheckpointError("The file has no production lineage. Use bootstrap for a measurement checkpoint.")
    with open(source, "rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()

    def after(conn, store, imported, runs):
        conn.execute(
            """INSERT INTO monitor.collector_lineage(lineage_id,baseline_digest,baseline_source,baseline_last_run)
               VALUES (%s,%s,'Gendannet fra eksporteret checkpoint',%s)""",
            (stamped, digest, max(runs)),
        )
        configured = configure_baseline(conn)
        return {**store_checkpoint(conn, store, imported, runs, keep=keep), "configured": configured}

    return {"lineage": stamped, **import_checkpoint(conn, source, after=after)}


def configure_baseline(conn):
    """Continue collecting every case that the baseline actually observed. Existing settings win.

    The phase 1B cases keep their measured discovery terms and bodies; other cases get only their
    official identifiers and the Council bodies named by EU Law Tracker.
    """
    from scripts.monitor.studies import STUDIES

    rows = conn.execute(
        """SELECT c.case_id,c.details FROM monitor.legislative_case c
           WHERE EXISTS(SELECT FROM monitor.source_observation o WHERE o.kind='case' AND o.entity_key=c.case_id)
             AND NOT EXISTS(SELECT FROM monitor.collection_config x WHERE x.case_id=c.case_id)
           ORDER BY c.case_id"""
    ).fetchall()
    for case, details in rows:
        details = details or {}
        celex, terms, bodies = STUDIES.get(case, (details.get("celex"), [], None))
        if bodies is None:
            bodies = [
                p.get("value")
                for i in details.get("institutions") or []
                if i.get("header") == "Council of the European Union"
                for p in i.get("properties") or []
                if p.get("value")
            ]
        terms = [t for t in terms if t != case and not t.upper().startswith("COM(")]
        conn.execute(
            """INSERT INTO monitor.collection_config(case_id,celex,com_reference,keywords,bodies,active)
               VALUES (%s,%s,%s,%s,%s,true)""",
            (case, celex, details.get("commission_reference"), terms, bodies),
        )
    return [r[0] for r in rows]


def export(conn, dest: Path):
    """Write the newest stored checkpoint for an off-site backup, verified like a restore."""
    dest = Path(dest)
    with TemporaryDirectory() as td:
        tmp = Path(td) / "checkpoint.sqlite"
        result = restore(conn, tmp)
        shutil.copyfile(tmp, dest)
    return result


def status(conn):
    info = lineage(conn)
    rows = conn.execute(
        """SELECT sequence,digest,last_run,byte_count,compressed IS NOT NULL,created_at
           FROM monitor.collector_checkpoint ORDER BY sequence DESC LIMIT 10"""
    ).fetchall()
    newest = conn.execute("SELECT max(run_id),max(observed) FROM monitor.collection_run").fetchone()
    return {
        "lineage": info and {k: (str(v) if k == "created_at" else v) for k, v in info.items()},
        "published_last_run": newest[0],
        "published_last_observed": instant(newest[1].isoformat()) if newest[1] else None,
        "checkpoints": [
            {
                "sequence": s,
                "digest": d,
                "last_run": r,
                "bytes": b,
                "restorable": k,
                "created_at": c.isoformat(),
            }
            for s, d, r, b, k, c in rows
        ],
    }
