"""Process the shared case request queue.

Jobs are claimed with FOR UPDATE SKIP LOCKED and the claim commits before any network call, so a
crash leaves a visible 'identifying' job that the next run recovers. Every identifier converges on
one canonical procedure. The collection configuration is keyed on that procedure, which removes
duplicates across identifiers and users.
"""

import json
from datetime import timedelta

from psycopg.types.json import Jsonb

from scripts.monitor.http import Client
from scripts.monitor.model import Batch

from .identifiers import Identifier
from .resolver import TechnicalFailure, Unidentified, identify

MAX_AUTOMATIC_ATTEMPTS = 3
STALE_CLAIM = timedelta(hours=2)


def _error(message):
    return " ".join(str(message).split())[:500]


def claim(conn, limit):
    """Claim a bounded batch. Only jobs that a user is still waiting for are processed."""
    with conn.transaction():
        conn.execute(
            """UPDATE monitor.case_request_job SET status='failed',next_attempt=now(),
               last_error='Afbrudt under identifikation',updated_at=now()
               WHERE status='identifying' AND updated_at<now()-%s::interval""",
            (f"{int(STALE_CLAIM.total_seconds())} seconds",),
        )
        rows = conn.execute(
            """SELECT identifier,scheme FROM monitor.case_request_job j
               WHERE (status='pending' OR (status='failed' AND attempts<%s)) AND next_attempt<=now()
                 AND EXISTS(SELECT FROM public.monitor_case_requests r
                            WHERE r.identifier=j.identifier AND r.status<>'cancelled')
               ORDER BY created_at,identifier LIMIT %s FOR UPDATE SKIP LOCKED""",
            (MAX_AUTOMATIC_ATTEMPTS, limit),
        ).fetchall()
        for identifier, _ in rows:
            conn.execute(
                """UPDATE monitor.case_request_job SET status='identifying',attempts=attempts+1,
                   updated_at=now() WHERE identifier=%s""",
                (identifier,),
            )
            conn.execute("SELECT monitor.sync_requests(%s)", (identifier,))
    return [Identifier(scheme, identifier) for identifier, scheme in rows]


def configure(conn, identity):
    """Add a verified case to collection. Existing operator settings are kept."""
    conn.execute(
        "INSERT INTO monitor.legislative_case(case_id) VALUES (%s) ON CONFLICT DO NOTHING",
        (identity.case,),
    )
    known = conn.execute(
        "SELECT active FROM monitor.collection_config WHERE case_id=%s", (identity.case,)
    ).fetchone()
    conn.execute(
        """INSERT INTO monitor.collection_config(case_id,celex,com_reference,keywords,bodies,active)
           VALUES (%s,%s,%s,'{}',%s,true)
           ON CONFLICT(case_id) DO UPDATE SET active=true,
             celex=coalesce(collection_config.celex,excluded.celex),
             com_reference=coalesce(collection_config.com_reference,excluded.com_reference)""",
        (identity.case, identity.celex, identity.com, identity.bodies),
    )
    return bool(known and known[0])


def finish(conn, item, identity=None, error=None, technical=False):
    with conn.transaction():
        if identity:
            was_active = configure(conn, identity)
            collected = conn.execute(
                "SELECT monitor.verified_case(%s) IS NOT NULL", (identity.case,)
            ).fetchone()[0]
            # A case that is already collected and active is ready at once. A new case waits for
            # the publication of its initial historical import.
            status = "ready" if was_active and collected else "collecting"
            conn.execute(
                """UPDATE monitor.case_request_job SET status=%s,case_id=%s,last_error=NULL,
                   detail=%s,updated_at=now() WHERE identifier=%s""",
                (status, identity.case, Jsonb(identity.as_detail()), item.value),
            )
            conn.execute("SELECT monitor.sync_requests(%s)", (item.value,))
            if status == "ready":
                conn.execute(
                    # The request's populærtitel comes along; an existing watch keeps its own.
                    """INSERT INTO public.monitor_watches(user_id,case_id,label)
                       SELECT user_id,%s,label FROM public.monitor_case_requests
                       WHERE identifier=%s AND status='ready'
                       ON CONFLICT(user_id,case_id) DO UPDATE SET label=excluded.label
                       WHERE monitor_watches.label IS NULL AND excluded.label IS NOT NULL""",
                    (identity.case, item.value),
                )
            return status
        status = "failed" if technical else "unidentified"
        conn.execute(
            """UPDATE monitor.case_request_job SET status=%s,last_error=%s,
               next_attempt=now()+make_interval(hours=>6*attempts),updated_at=now() WHERE identifier=%s""",
            (status, _error(error), item.value),
        )
        conn.execute("SELECT monitor.sync_requests(%s)", (item.value,))
        return status


def process(conn, limit=5, resolve=identify, client=None):
    """Identify at most ``limit`` jobs. Returns a summary and the cases waiting for collection."""
    batch = Batch()
    client = client or Client(batch)
    outcome = {}
    for item in claim(conn, limit):
        try:
            identity = resolve(item, client, batch)
            status = finish(conn, item, identity=identity)
        except Unidentified as error:
            status = finish(conn, item, error=error)
        except TechnicalFailure as error:
            status = finish(conn, item, error=error, technical=True)
        except (KeyError, TypeError, AttributeError, IndexError, ValueError) as error:
            # Unexpected source shapes must not block the daily run. Database errors propagate.
            status = finish(conn, item, error=f"Uventet kildesvar: {type(error).__name__}", technical=True)
        outcome[item.value] = status
    waiting = [
        r[0]
        for r in conn.execute(
            """SELECT DISTINCT case_id FROM monitor.case_request_job
               WHERE status='collecting' AND case_id IS NOT NULL ORDER BY case_id"""
        )
    ]
    counts = {}
    for status in outcome.values():
        counts[status] = counts.get(status, 0) + 1
    return {
        "processed": outcome,
        "counts": counts,
        "collecting": waiting,
        "checks": json.loads(json.dumps(batch.checks, default=str)),
    }
