"""The daily production run.

Order: time gate -> exclusive lock -> restore checkpoint -> identify requests -> collect ->
publish data, checkpoint and run record in one transaction -> derive digests -> deliver -> alerts.
A failure before publication changes nothing in PostgreSQL. A failure after publication leaves the
published data and checkpoint intact; notifications resume on the next run.
"""

import hashlib
import html
import json
import os
import shutil
from contextlib import closing as closing_db
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

from scripts.monitor import deadline
from scripts.monitor.measurement import collect
from scripts.monitor.sources.council_register import RegisterSettings
from scripts.monitor.sources.parlament_at import AtSettings
from scripts.monitor.sources.wk_lists import WkSettings
from scripts.monitor.store import Store

from . import case_requests, checkpoints, closing, text_cleanup
from .importer import import_checkpoint
from .mail import MailSettings, MemoryTransport, ResendTransport, deliver
from .notifications import build_digests
from .resolver import identify
from .target import PostgresTarget

COPENHAGEN = ZoneInfo("Europe/Copenhagen")
RUN_LOCK = 7226030157
EARLIEST_LOCAL_HOUR = 6
ALERT_SOURCES = ("tracker", "cellar", "rss", "identity", "tracker_xml", "eurlex", "register", "parlament_at_run",
                 "wk_list_run")


class ProductionTarget(PostgresTarget):
    """Publication stores the checkpoint and links the run record inside the import transaction."""

    def __init__(self, conn, production_run, initialized=False, keep=checkpoints.KEEP):
        super().__init__(conn)
        self.production_run = production_run
        self.initialized = initialized
        self.keep = keep
        # Closed cases removed from the working copy; removed from PostgreSQL in the same publication.
        self.closing = closing.Plan()
        self.purged = []
        self.checkpoint_seconds = None

    def project_rss_inbox(self, batch, studies, known, prior, db):
        """The retained RSS archive, read incrementally (scripts/backend/rss_inbox.py). Returns the
        projection state that the collection stores with the run's facts."""
        if os.environ.get("MONITOR_RSS_ENABLED") == "true":
            from .rss_inbox import project_archive

            return project_archive(self.conn, batch, studies, known, prior, db)
        return None

    def wk_list_feed(self):
        """Council notes titled "List of working papers" in the retained RSS archive (phase 6C)."""
        if os.environ.get("MONITOR_RSS_ENABLED") != "true":
            return []
        if not self.conn.execute("SELECT to_regclass('monitor.rss_payload') IS NOT NULL").fetchone()[0]:
            return []
        return self.conn.execute(
            """SELECT DISTINCT p.item->>'version', coalesce(p.item->'fields'->'description'->>0,
                 p.item->'fields'->'title'->>0), p.item->'fields'->'link'->>0, p.item->>'access'
               FROM monitor.rss_payload p
               WHERE coalesce(p.item->'fields'->'description'->>0,'') ILIKE '%list of working papers%'"""
        ).fetchall()

    def publish(self, state):
        def after(conn, store, digest, runs):
            if self.initialized:
                conn.execute(
                    """INSERT INTO monitor.collector_lineage
                       (lineage_id,baseline_digest,baseline_source,baseline_last_run)
                       VALUES (%s::uuid,%s,'Ny tom indsamlingshistorik',%s)""",
                    (checkpoints.checkpoint_lineage(store.db), digest, max(runs)),
                )
            started = monotonic()
            info = checkpoints.store_checkpoint(conn, store, digest, runs, self.production_run, self.keep)
            self.checkpoint_seconds = round(monotonic() - started, 3)
            self.purged = closing.purge_database(conn, self.closing)
            conn.execute(
                """UPDATE monitor.production_run SET collection_run=%s,checkpoint_digest=%s
                   WHERE production_run_id=%s""",
                (max(runs), digest, self.production_run),
            )
            return info

        return import_checkpoint(self.conn, state.db, after=after)


def _now(now=None):
    return (now or datetime.now(UTC)).astimezone(UTC)


def gate(conn, trigger, force, now):
    """Scheduled runs start at 06.00 Copenhagen time at the earliest and once per local day."""
    local = now.astimezone(COPENHAGEN)
    if trigger != "schedule" or force:
        return None
    if local.hour < EARLIEST_LOCAL_HOUR:
        return "before_window"
    done = conn.execute(
        """SELECT 1 FROM monitor.production_run WHERE local_day=%s AND status IN ('succeeded','partial')""",
        (local.date(),),
    ).fetchone()
    return "already_completed" if done else None


def signatures(report, requests, error=None):
    found = {}
    if error:
        found[f"run_failed:{type(error).__name__}"] = f"Produktionskørslen fejlede: {type(error).__name__}"
    for check in (report or {}).get("problems", []):
        if check.get("source") in ALERT_SOURCES and check.get("status") in ("failed", "blocked", "partial"):
            key = f"{check['source']}:{check['status']}:{check.get('case') or 'fælles'}:{check.get('query') or ''}"
            found[key] = f"Kildeproblem: {check['source']} ({check['status']}) for {check.get('case') or 'alle sager'}"
    for gap in (report or {}).get("gaps", []):
        found["gap:" + gap] = "Muligt dækningshul: " + gap
    failed = [k for k, v in (requests or {}).get("processed", {}).items() if v == "failed"]
    if failed:
        found["requests_failed"] = f"{len(failed)} sagsanmodning(er) fik en teknisk fejl"
    return found


def record_alerts(conn, found, now, observed_everything):
    """Store alert state. Only new or re-appearing signatures are reported, which avoids repeat spam."""
    fresh = []
    with conn.transaction():
        for key, summary in sorted(found.items()):
            row = conn.execute(
                "SELECT resolved_at FROM monitor.operational_alert WHERE signature=%s FOR UPDATE", (key,)
            ).fetchone()
            if not row:
                conn.execute(
                    """INSERT INTO monitor.operational_alert(signature,summary,first_seen,last_seen)
                       VALUES (%s,%s,%s,%s)""",
                    (key, summary[:1000], now, now),
                )
                fresh.append(key)
                continue
            if row[0] is not None:
                fresh.append(key)
            conn.execute(
                """UPDATE monitor.operational_alert SET last_seen=%s,occurrences=occurrences+1,
                   resolved_at=NULL,summary=%s WHERE signature=%s""",
                (now, summary[:1000], key),
            )
        if observed_everything:
            conn.execute(
                """UPDATE monitor.operational_alert SET resolved_at=%s
                   WHERE resolved_at IS NULL AND NOT (signature = ANY(%s))""",
                (now, list(found)),
            )
    return fresh


def queue_alert(conn, settings, fresh, found, day, production_run):
    if not fresh or settings.mode == "off" or not settings.alert_recipient:
        return None
    digest = hashlib.sha256("\n".join(sorted(fresh)).encode()).hexdigest()[:24]
    lines = [found[k] for k in sorted(fresh)]
    text = (
        "Nye driftsproblemer i EU Legislative Monitor:\n\n"
        + "\n".join("- " + x for x in lines)
        + f"\n\nSe kørselsstatus: {settings.app_url}/\nSamme problem rapporteres igen, først når det har været løst.\n"
    )
    page = (
        '<!doctype html><html lang="da"><head><meta charset="utf-8"><title>Driftsadvarsel</title></head><body>'
        "<h1 style=\"font-size:18px\">Driftsadvarsel</h1><ul>"
        + "".join(f"<li>{html.escape(x)}</li>" for x in lines)
        + "</ul></body></html>"
    )
    status = "pending" if settings.mode == "send" else "dry_run"
    row = conn.execute(
        """INSERT INTO monitor.notification(kind,digest_day,idempotency_key,recipient,subject,html,body_text,
             status,production_run)
           VALUES ('alert',%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT(idempotency_key) DO NOTHING
           RETURNING notification_id""",
        (day, f"alert-{day.isoformat()}-{digest}", settings.alert_recipient,
         f"Driftsadvarsel: {len(lines)} nye problemer", page, text, status, production_run),
    ).fetchone()
    if row:
        conn.execute(
            "UPDATE monitor.operational_alert SET last_notified=now() WHERE signature = ANY(%s)", (fresh,)
        )
    return bool(row)


def transport_for(settings, transport=None):
    if transport is not None or settings.mode != "send":
        return transport or MemoryTransport()
    return ResendTransport(settings.api_key)


def _short(error):
    return " ".join(f"{type(error).__name__}: {error}".split())[:2000]


def run(
    conn,
    output,
    *,
    trigger="manual",
    force=False,
    allow_initialize=False,
    pdf_limit=8,
    priority_limit=8,
    request_limit=5,
    mail=None,
    transport=None,
    collect_fn=collect,
    resolve=identify,
    now=None,
    keep=checkpoints.KEEP,
    checkpoint_copy=None,
    register=None,
    parliament_at=None,
    wk=None,
    time_budget=None,
):
    """`time_budget` (seconds, counted from the start of this call) limits when the supplementary
    sources may start new requests (scripts/monitor/deadline.py). Publication, report and checkpoint
    copy always run after it."""
    now = _now(now)
    # Disabled unless the environment configures it. Fase 1B never passes register settings.
    register = register or RegisterSettings.from_env()
    parliament_at = parliament_at or AtSettings.from_env()
    wk = wk or WkSettings.from_env()
    day = now.astimezone(COPENHAGEN).date()
    mail = mail or MailSettings.from_env()
    output = Path(output)
    reason = gate(conn, trigger, force, now)
    if reason:
        return {"status": "skipped", "reason": reason, "local_day": day.isoformat()}
    if not conn.execute("SELECT pg_try_advisory_lock(%s)", (RUN_LOCK,)).fetchone()[0]:
        return {"status": "skipped", "reason": "another_run_in_progress", "local_day": day.isoformat()}
    summary = {"local_day": day.isoformat(), "trigger": trigger, "phases_s": {}}
    phases = summary["phases_s"]
    if time_budget:
        summary["time_budget_s"] = time_budget
    deadline.start(time_budget)
    production_run = None
    report = requests = None
    try:
        # A previous writer may have finished between the optimistic gate and acquiring the lock.
        if reason := gate(conn, trigger, force, now):
            return {"status": "skipped", "reason": reason, "local_day": day.isoformat()}
        # The session lock is held, so any 'running' row belongs to an interrupted process.
        conn.execute(
            """UPDATE monitor.production_run SET status='interrupted',finished_at=clock_timestamp(),
               error='Kørslen blev afbrudt før afslutning' WHERE status='running'"""
        )
        automation = os.environ.get("GITHUB_RUN_ID")
        if automation and os.environ.get("GITHUB_RUN_ATTEMPT"):
            automation += "-" + os.environ["GITHUB_RUN_ATTEMPT"]
        production_run = conn.execute(
            """INSERT INTO monitor.production_run(local_day,trigger,status,automation_run)
               VALUES (%s,%s,'running',%s) RETURNING production_run_id""",
            (day, trigger, automation),
        ).fetchone()[0]
        with TemporaryDirectory(prefix="eulm-") as work:
            state_path = Path(work) / "monitor.sqlite"
            started = monotonic()
            restored = checkpoints.restore(conn, state_path, allow_initialize=allow_initialize)
            phases["checkpoint_restore"] = round(monotonic() - started, 3)
            summary["restored"] = {k: restored[k] for k in ("initialized", "last_run") if k in restored}
            # Header processing: text beyond the document header leaves the working copy before
            # collection and is published with this run, or not at all (scripts/backend/text_cleanup.py).
            started = monotonic()
            summary["text_cleanup"] = text_cleanup.clean_file(state_path)
            phases["text_cleanup"] = round(monotonic() - started, 3)
            started = monotonic()
            requests = case_requests.process(conn, request_limit, resolve=resolve)
            phases["case_requests"] = round(monotonic() - started, 3)
            summary["requests"] = {"counts": requests["counts"], "collecting": requests["collecting"]}
            target = ProductionTarget(conn, production_run, restored["initialized"], keep)
            store = Store(state_path)
            with closing_db(store.db):
                # Closed cases that nobody follows leave the working copy before collection.
                target.closing = closing.purge_store(store, closing.prepare(conn))
                started = monotonic()
                report = collect_fn(
                    store,
                    output,
                    pdf_limit,
                    target=target,
                    priority_cases=requests["collecting"],
                    priority_limit=priority_limit,
                    register=register,
                    parliament_at=parliament_at,
                    wk=wk,
                )
                if target.closing and not (report.get("publication") or {}).get("digest"):
                    # Without any active case the collector publishes nothing; the deletion still is.
                    report["publication"] = target.publish(store)
                phases["collection_and_publication"] = round(monotonic() - started, 3)
                phases.update(report.get("phases_s", {}))
                if target.checkpoint_seconds is not None:
                    phases["checkpoint_store"] = target.checkpoint_seconds
            summary["closed_cases"] = {"planned": sorted(target.closing.cases), "purged": target.purged}
            if checkpoint_copy:
                started = monotonic()
                shutil.copyfile(state_path, checkpoint_copy)
                phases["checkpoint_copy"] = round(monotonic() - started, 3)
        publication = report.get("publication") or {}
        supplementary_failed = any(
            c.get("source") in ("parlament_at_run", "wk_list_run", "time_budget")
            or (c.get("query") == "wk_list_discovery" and c.get("status") in ("blocked", "failed", "partial"))
            for c in report.get("problems", ())
        )
        summary.update(
            collection_status=report.get("status", "collected"),
            complete=False if supplementary_failed else report.get("complete"),
            http_attempts=report.get("resources", {}).get("http_attempts", {}),
            gaps=report.get("gaps", []),
            cases=len(report.get("cases", {})),
            problems=len(report.get("problems", [])),
            publication={k: publication.get(k) for k in ("digest", "already_imported", "versions", "checkpoint")},
            register=report.get("register") or {"mode": register.mode, "status": "not_reported"},
            parliament_at=report.get("parliament_at") or {"mode": parliament_at.mode, "status": "not_reported"},
            wk_lists=report.get("wk_lists") or {"mode": wk.mode, "status": "not_reported"},
        )
        # A queued case that the run attempted but could not evidence returns to the retry queue.
        if publication.get("digest"):
            stalled = conn.execute(
                """UPDATE monitor.case_request_job j SET status='failed',next_attempt=now()+interval '6 hours',
                     last_error='Indsamlingen gav ingen kildebelæg for sagen',updated_at=now()
                   WHERE status='collecting' AND EXISTS(SELECT FROM monitor.source_check c
                     WHERE c.run_id=(SELECT collection_run FROM monitor.production_run WHERE production_run_id=%s)
                       AND c.case_id=j.case_id) RETURNING identifier""",
                (production_run,),
            ).fetchall()
            for (identifier,) in stalled:
                conn.execute("SELECT monitor.sync_requests(%s)", (identifier,))
            summary["requests"]["stalled"] = len(stalled)
        started = monotonic()
        summary["notifications"] = build_digests(conn, mail, day, production_run)
        found = signatures(report, requests)
        fresh = record_alerts(conn, found, now, observed_everything=True)
        summary["alerts"] = {"active": len(found), "new": len(fresh)}
        summary["alerts"]["queued"] = queue_alert(conn, mail, fresh, found, day, production_run)
        summary["delivery"] = deliver(conn, transport_for(mail, transport), mail)
        if summary["delivery"].get("unresolved"):
            more = {"mail_unresolved": "Mindst én mail har uafklaret afsendelsesstatus og kræver kontrol"}
            if record_alerts(conn, more, now, observed_everything=False):
                queue_alert(conn, mail, list(more), more, day, production_run)
        phases["notifications"] = round(monotonic() - started, 3)
        partial = (
            summary["complete"] is False
            or bool(requests["counts"].get("failed"))
            or bool(summary["requests"].get("stalled"))
        )
        summary["status"] = "partial" if partial else "succeeded"
        conn.execute(
            """UPDATE monitor.production_run SET status=%s,finished_at=clock_timestamp(),summary=%s
               WHERE production_run_id=%s""",
            (summary["status"], Jsonb(summary), production_run),
        )
    except Exception as error:
        summary.update(status="failed", error=_short(error))
        if production_run is not None:
            try:
                conn.execute(
                    """UPDATE monitor.production_run SET status='failed',finished_at=clock_timestamp(),
                       error=%s,summary=%s WHERE production_run_id=%s""",
                    (summary["error"], Jsonb(summary), production_run),
                )
                found = signatures(report, requests, error)
                fresh = record_alerts(conn, found, now, observed_everything=False)
                queue_alert(conn, mail, fresh, found, day, production_run)
                deliver(conn, transport_for(mail, transport), mail)
            except psycopg.Error:
                pass
    finally:
        deadline.clear()
        try:
            conn.execute("SELECT pg_advisory_unlock(%s)", (RUN_LOCK,))
        except psycopg.Error:
            pass
    output.mkdir(parents=True, exist_ok=True)
    (output / "production.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str) + "\n")
    return summary
