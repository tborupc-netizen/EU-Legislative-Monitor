"""Turn published change events into one Danish digest per user and local day.

* A change reaches a (user, case) pair at most once: monitor.notification_item has that primary key.
* Changes from the run that first collected a case are history (monitor.case_activation), and a
  watch only sees changes after it was created or re-enabled (monitor_watches.notify_after).
* Rendering happens once, before delivery. Retries therefore reuse the identical payload.
"""

import html
from collections import defaultdict
from datetime import date
from urllib.parse import quote, urlsplit

from psycopg.types.json import Jsonb

from .mail import MailSettings

CATEGORY = {
    "new_document": "documents",
    "new_revision": "versions",
    "new_version": "versions",
    "new_addendum": "versions",
    "new_corrigendum": "versions",
    "access_changed": "access",
    "language_access_changed": "access",
    "new_language": "languages",
    "new_meeting": "meetings",
    "meeting_moved": "meetings",
    "meeting_status_changed": "meetings",
    "meeting_cancelled": "meetings",
    "new_agenda_item": "agenda",
    "case_document_link": "relations",
    "meeting_document_link": "relations",
}
SECTIONS = {
    "documents": "Nye dokumenter og versioner",
    "versions": "Nye dokumenter og versioner",
    "access": "Ændret offentlighedsstatus",
    "languages": "Nye offentlige sprogudgaver",
    "meetings": "Møder",
    "agenda": "Dagsordener",
    "relations": "Nye dokumentrelationer",
}
LABELS = {
    "new_document": "Nyt dokument",
    "new_revision": "Ny revision",
    "new_version": "Ny version",
    "new_addendum": "Nyt tillæg",
    "new_corrigendum": "Ny rettelse",
    "access_changed": "Ændret offentlighedsstatus",
    "language_access_changed": "Ændret adgang til sprogudgave",
    "new_language": "Ny offentlig sprogudgave",
    "new_meeting": "Nyt bekræftet møde",
    "meeting_moved": "Mødet er flyttet",
    "meeting_status_changed": "Ændret mødestatus",
    "meeting_cancelled": "Mødet er aflyst",
    "new_agenda_item": "Nyt dagsordenspunkt",
    "case_document_link": "Dokument knyttet til sagen",
    "meeting_document_link": "Dokument knyttet til møde",
}
ACCESS = {
    "public": "Offentlig",
    "partial": "Delvist offentlig",
    "not_public": "Ikke offentlig",
    "unknown": "Uafklaret",
}
MONTHS = "januar februar marts april maj juni juli august september oktober november december".split()
STRUCTURAL = (
    "Rådets dokumentregister hentes ikke automatisk, fordi Rådets robots.txt ikke tillader det. "
    "Ikke-offentlige dokumenter kendes kun, når en anden kilde nævner dem.",
    "Rådets RSS-feeds viser et begrænset vindue med de seneste poster. Kortlivede poster mellem to "
    "kørsler kan overses.",
    "Mødedagsordener og mødedatoer kan ændres. Et møde vises kun som bekræftet med kildebelæg for sagen.",
    "Fra offentliggjorte danske og engelske PDF-udgaver læses kun dokumenthovedet (første side). "
    "Der foretages ikke OCR.",
)


def danish_date(value):
    if not value:
        return "uden dato"
    d = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return f"{d.day}. {MONTHS[d.month - 1]} {d.year}"


def official(url):
    """Only HTTPS links on europa.eu are presented as official links."""
    if not url:
        return None
    p = urlsplit(url)
    host = (p.hostname or "").lower()
    if p.scheme == "https" and not p.username and (host == "europa.eu" or host.endswith(".europa.eu")):
        return url
    return None


def _unwrap(value):
    return value if not isinstance(value, Jsonb) else value.obj


def candidates(conn):
    """Unassigned, non-baseline changes for active watches with mail enabled."""
    return conn.execute(
        """SELECT w.user_id,w.case_id,c.source_row,c.event_type,c.subject_key,c.old_value,c.new_value,
                  w.languages,w.event_types,c.run_id
           FROM public.monitor_watches w
           JOIN monitor.case_change c ON c.case_id=w.case_id AND c.source_row>w.notify_after AND NOT c.baseline
           LEFT JOIN public.monitor_notification_settings s ON s.user_id=w.user_id
           WHERE w.active AND w.email AND coalesce(s.email_enabled,true)
             AND NOT EXISTS(SELECT FROM monitor.notification_item i
                            WHERE i.user_id=w.user_id AND i.case_id=w.case_id AND i.change_row=c.source_row)
           ORDER BY w.user_id,w.case_id,c.source_row"""
    ).fetchall()


class Lookup:
    """Read the published state needed to describe a change. Cached per run."""

    def __init__(self, conn):
        self.conn = conn
        self._versions, self._meetings, self._cases = {}, {}, {}

    def case(self, case_id):
        if case_id not in self._cases:
            row = self.conn.execute(
                """SELECT c.title,c.short_title,cc.com_reference,cc.keywords
                   FROM monitor.legislative_case c LEFT JOIN monitor.collection_config cc USING(case_id)
                   WHERE case_id=%s""",
                (case_id,),
            ).fetchone()
            title, short, com, words = row or (None, None, None, [])
            self._cases[case_id] = {
                "title": title,
                "short_title": short,
                "terms": [t for t in (case_id, com, short, *(words or [])) if t],
            }
        return self._cases[case_id]

    def version(self, key):
        if key not in self._versions:
            row = self.conn.execute(
                """SELECT v.version_id,v.base_id,v.version_label,v.access,v.source_url,v.subject_label,
                     coalesce(v.title,(SELECT e.title FROM monitor.edition e WHERE e.version_id=v.version_id
                       AND e.title IS NOT NULL ORDER BY (e.language='en') DESC,(e.language='da') DESC,e.language LIMIT 1))
                   FROM monitor.version v WHERE v.version_id=%s""",
                (key,),
            ).fetchone()
            if not row:
                self._versions[key] = None
                return None
            files = self.conn.execute(
                """SELECT e.language,f.url,f.component FROM monitor.release_file f
                   JOIN monitor.edition e USING(edition_id) JOIN monitor.version v USING(version_id)
                   WHERE v.version_id=%s AND f.active AND monitor.allowed(v.access,e.access,f.release_kind)
                   ORDER BY e.language,f.component""",
                (key,),
            ).fetchall()
            langs = self.conn.execute(
                """SELECT e.language,monitor.effective_access(v.access,e.access) FROM monitor.edition e
                   JOIN monitor.version v USING(version_id) WHERE e.version_id=%s ORDER BY e.language""",
                (key,),
            ).fetchall()
            self._versions[key] = {
                "version_id": row[0],
                "base_id": row[1],
                "label": row[2],
                "access": row[3],
                "source_url": official(row[4]),
                "subject": row[5],
                "title": row[6],
                "files": [(lang, official(url), comp) for lang, url, comp in files if official(url)],
                "editions": {lang: str(access) for lang, access in langs},
            }
        return self._versions[key]

    def latest_of_base(self, base, case_id):
        row = self.conn.execute(
            """SELECT v.version_id FROM monitor.version v JOIN monitor.relation r USING(version_id)
               WHERE v.base_id=%s AND r.kind='case_document' AND r.case_id=%s
               ORDER BY v.document_date DESC NULLS LAST,v.version_id DESC LIMIT 1""",
            (base, case_id),
        ).fetchone()
        return row and self.version(row[0])

    def meeting(self, key, case_id):
        cache = (key, case_id)
        if cache not in self._meetings:
            row = self.conn.execute(
                """SELECT m.meeting_id,m.body,m.title,m.meeting_date,m.status,m.source_url,
                     monitor.meeting_block_id(%s,m.meeting_date,m.meeting_id),
                     (SELECT CASE WHEN rv.decision='approved' THEN 'confirmed' ELSE r.automatic_confidence::text END
                      FROM monitor.relation r LEFT JOIN LATERAL (SELECT decision FROM monitor.relation_review x
                        WHERE x.relation_id=r.relation_id ORDER BY observed DESC LIMIT 1) rv ON true
                      WHERE r.kind='case_meeting' AND r.case_id=%s AND r.meeting_id=m.meeting_id
                        AND rv.decision IS DISTINCT FROM 'rejected')
                   FROM monitor.meeting m WHERE m.meeting_id=%s""",
                (case_id, case_id, key),
            ).fetchone()
            self._meetings[cache] = (
                None
                if not row
                else {
                    "id": row[0],
                    "body": row[1] or row[2],
                    "date": row[3],
                    "status": row[4],
                    "url": official(row[5]),
                    "block": row[6],
                    "confidence": row[7],
                }
            )
        return self._meetings[cache]

    def block_known_before(self, meeting, case_id, run_id):
        """True if another confirmed registration of the same case and date was published before
        this run: the change adds a source to a known meeting date, not a new meeting."""
        if not meeting.get("block") or run_id is None:
            return False
        return self.conn.execute(
            """SELECT EXISTS(SELECT FROM monitor.meeting m
                 JOIN monitor.relation r ON r.kind='case_meeting' AND r.case_id=%s AND r.meeting_id=m.meeting_id
                 JOIN monitor.source_observation o ON o.relation_id=r.relation_id
                 WHERE monitor.meeting_block_id(%s,m.meeting_date,m.meeting_id)=%s AND m.meeting_id<>%s
                   AND r.automatic_confidence='confirmed'
                   AND o.observed<(SELECT observed FROM monitor.collection_run WHERE run_id=%s))""",
            (case_id, case_id, meeting["block"], meeting["id"], run_id),
        ).fetchone()[0]

    def relation(self, key):
        row = self.conn.execute(
            "SELECT kind,case_id,meeting_id,version_id FROM monitor.relation WHERE relation_id=%s", (key,)
        ).fetchone()
        return row and dict(zip(("kind", "case_id", "meeting_id", "version_id"), row))


def describe(lookup, case_id, event_type, subject, old, new, languages, run_id=None):
    """Return a renderable item, or None when the change is not a notifiable event."""
    old, new = _unwrap(old), _unwrap(new)
    category = CATEGORY.get(event_type)
    if not category:
        return None
    item = {"type": event_type, "label": LABELS[event_type], "category": category}
    if event_type == "new_document":
        version = lookup.latest_of_base(subject, case_id)
        return version and {**item, "version": version}
    if category == "versions":
        version = lookup.version(subject)
        return version and {**item, "version": version}
    if event_type == "access_changed":
        if new == "unknown":
            return None  # Lost evidence is not a disclosure change.
        version = lookup.version(subject)
        return version and {**item, "version": version, "old": old, "new": new}
    if event_type in ("language_access_changed", "new_language"):
        version_key, _, lang = subject.rpartition("@")
        if lang not in languages:
            return None
        version = lookup.version(version_key)
        if not version:
            return None
        current = version["editions"].get(lang)
        if event_type == "new_language":
            if current != "public":
                return None
            return {**item, "version": version, "language": lang}
        if new == "unknown":
            return None
        if new == "public":
            item.update(category="languages", label="Sprogudgave offentliggjort")
        return {**item, "version": version, "language": lang, "old": old, "new": new}
    if category in ("meetings", "agenda"):
        meeting = lookup.meeting(subject, case_id)
        if not meeting:
            return None
        allowed = ("confirmed",) if event_type in ("new_meeting", "new_agenda_item") else ("confirmed", "probable")
        if meeting["confidence"] not in allowed:
            return None
        if event_type == "new_meeting" and lookup.block_known_before(meeting, case_id, run_id):
            return None  # another source for an already notified meeting date
        if event_type == "new_agenda_item":
            if old == "agenda" and not any(
                t.casefold() in str(new).casefold() for t in lookup.case(case_id)["terms"]
            ):
                return None  # Other items on the same Council agenda.
            if old == "agenda_versions":
                version = lookup.version(str(new))
                return {**item, "meeting": meeting, "version": version, "agenda": str(new)}
        return {**item, "meeting": meeting, "old": old, "new": new}
    if category == "relations":
        if new != "confirmed":
            return None
        relation = lookup.relation(subject)
        if not relation:
            return None
        version = lookup.version(relation["version_id"])
        if relation["kind"] == "meeting_document":
            meeting = lookup.meeting(relation["meeting_id"], case_id)
            if not meeting or meeting["confidence"] != "confirmed":
                return None
            return version and {**item, "version": version, "meeting": meeting}
        return version and {**item, "version": version}
    return None


def collect_items(conn):
    """Group notifiable items per user and case. Returns the change rows to mark as handled."""
    lookup = Lookup(conn)
    users = defaultdict(lambda: defaultdict(list))
    rows = defaultdict(set)
    for user, case_id, row, event_type, subject, old, new, languages, wanted, run_id in candidates(conn):
        item = describe(lookup, case_id, event_type, subject, old, new, languages or ["da", "en"], run_id)
        # Every examined change is assigned to the digest, also when filtered, so it is never
        # reconsidered. Filtered changes are not rendered.
        rows[user].add((case_id, row))
        if item and (not wanted or item["category"] in wanted):
            users[user][case_id].append({**item, "row": row})
    for cases in users.values():
        for case_id in cases:
            cases[case_id] = condense(cases[case_id])
    return users, rows, lookup


def condense(items):
    """One entry per version and section: a new version already lists its published languages."""
    def vid(item):
        return (item.get("version") or {}).get("version_id")

    listed = {vid(i) for i in items if i["category"] in ("documents", "versions")}
    access = {vid(i) for i in items if i["type"] == "access_changed"}
    languages, result, blocks = {}, [], set()
    for item in items:
        v = vid(item)
        if item["type"] == "new_meeting":
            # One entry per case and meeting date, however many sources registered it.
            block = (item.get("meeting") or {}).get("block")
            if block in blocks:
                continue
            blocks.add(block)
        if item["category"] == "languages":
            if v in listed:
                continue
            if v in languages:
                languages[v]["languages"].append(item["language"])
                continue
            item = {**item, "languages": [item["language"]]}
            languages[v] = item
        elif item["type"] == "language_access_changed" and v in access:
            continue
        result.append(item)
    return result


def _app(settings, case_id, tab, base=None):
    url = f"{settings.app_url}/sag/{quote(case_id, safe='')}?fane={tab}"
    return url + ("&dokument=" + quote(base, safe="") if base else "")


def _name(case):
    return case.get("short_title") or case.get("title") or "Titel ikke oplyst"


def render_item(item, settings, case_id):
    """One entry as (html, text)."""
    e = html.escape
    parts, text = [], []
    version, meeting = item.get("version"), item.get("meeting")
    head = item["label"]
    if version:
        title = version["title"] or "Titel ikke oplyst i kilden"
        subject = f" · {version['subject']}" if version.get("subject") else ""
        head += f": {version['version_id']}"
        parts.append(f"<strong>{e(head)}</strong><br>{e(title)}{e(subject)}")
        text.append(f"- {head}\n  {title}{subject}")
        status = ACCESS.get(version["access"], "Uafklaret")
        published = sorted({lang.upper() for lang, _, _ in version["files"]})
        metadata = sorted(lang.upper() for lang in version["editions"])
        detail = f"Adgang: {status}"
        if "old" in item and item["type"] == "access_changed":
            detail = f"Adgang: {ACCESS.get(item['old'], 'Uafklaret')} → {ACCESS.get(item['new'], 'Uafklaret')}"
        if item.get("languages") or item.get("language"):
            langs = item.get("languages") or [item["language"]]
            detail += " · Sprog: " + " · ".join(sorted(x.upper() for x in langs))
        detail += " · Offentliggjorte PDF-udgaver: " + (" · ".join(published) or "ingen verificerede")
        if metadata:
            detail += f" · Sprog i metadata: {len(metadata)}"
        parts.append(f"<br><small>{e(detail)}</small>")
        text.append(f"  {detail}")
        links = [("Åbn i monitoren", _app(settings, case_id, "dokumenter", version["base_id"]))]
        links += [(f"PDF {lang.upper()}" + (f" ({comp})" if comp != "main" else ""), url)
                  for lang, url, comp in version["files"][:4]]
        if not version["files"] and version["source_url"]:
            links.append(("Officiel kilde", version["source_url"]))
    else:
        links = []
    if meeting:
        when = danish_date(meeting["date"])
        line = f"{meeting['body'] or 'Møde'} · {when}"
        if item["type"] == "meeting_moved":
            line = f"{meeting['body'] or 'Møde'} · {danish_date(item.get('old'))} → {danish_date(item.get('new'))}"
        if item["type"] == "meeting_cancelled" or meeting.get("status") == "cancelled":
            line += " · AFLYST"
        if item["type"] == "new_agenda_item" and not version:
            line += f" · {item.get('new')}"
        if not version:
            parts.append(f"<strong>{e(item['label'])}</strong><br>{e(line)}")
            text.append(f"- {item['label']}\n  {line}")
        else:
            parts.append(f"<br><small>{e(line)}</small>")
            text.append(f"  {line}")
        links.append(("Møder i monitoren", _app(settings, case_id, "moeder")))
        if meeting["url"]:
            links.append(("Officiel mødeside", meeting["url"]))
    anchors = " · ".join(f'<a href="{e(url, quote=True)}">{e(label)}</a>' for label, url in links)
    if anchors:
        parts.append(f"<br><small>{anchors}</small>")
        text.extend(f"  {label}: {url}" for label, url in links)
    return "<li style=\"margin:0 0 12px\">" + "".join(parts) + "</li>", "\n".join(text)


def coverage(conn):
    row = conn.execute(
        "SELECT complete,gaps FROM monitor.collection_run ORDER BY run_id DESC LIMIT 1"
    ).fetchone()
    notes = []
    if row and row[0] is False:
        notes.append("Seneste indsamling var ufuldstændig. Ændringer kan mangle og komme senere.")
    if row and row[1]:
        notes.append("Mulige dækningshuller i seneste kørsel: " + "; ".join(row[1][:5]))
    return notes


def render_digest(user_cases, lookup, settings: MailSettings, day, notes):
    e = html.escape
    total = sum(len(items) for items in user_cases.values())
    subject = f"EU-lovgivning: {total} {'ændring' if total == 1 else 'ændringer'} i " + (
        f"{len(user_cases)} sager" if len(user_cases) > 1 else "1 sag"
    ) + f" – {danish_date(day)}"
    body, text = [], [f"Daglig oversigt {danish_date(day)}", ""]
    for case_id in sorted(user_cases):
        case = lookup.case(case_id)
        url = _app(settings, case_id, "overblik")
        body.append(
            f'<h2 style="font-size:17px;margin:24px 0 4px">{e(_name(case))}</h2>'
            f'<p style="margin:0 0 8px;color:#555">{e(case_id)} · <a href="{e(url, quote=True)}">Åbn sagen</a></p>'
        )
        text += [f"{_name(case)} ({case_id})", f"Åbn sagen: {url}", ""]
        sections = defaultdict(list)
        for item in user_cases[case_id]:
            sections[SECTIONS[item["category"]]].append(item)
        for section in dict.fromkeys(SECTIONS.values()):
            if not sections.get(section):
                continue
            body.append(f'<h3 style="font-size:14px;margin:12px 0 6px">{e(section)}</h3><ul style="padding-left:18px">')
            text.append(section.upper())
            for item in sections[section]:
                h, t = render_item(item, settings, case_id)
                body.append(h)
                text.append(t)
            body.append("</ul>")
            text.append("")
    limits = [*notes, *STRUCTURAL]
    body.append('<h3 style="font-size:14px;margin:20px 0 6px">Dækning og begrænsninger</h3><ul style="padding-left:18px;color:#555">')
    body.extend(f"<li>{e(n)}</li>" for n in limits)
    body.append("</ul>")
    text += ["DÆKNING OG BEGRÆNSNINGER", *(f"- {n}" for n in limits), ""]
    settings_url = settings.app_url + "/indstillinger"
    footer = (
        "Du modtager denne mail, fordi du overvåger sagerne ovenfor i EU Legislative Monitor. "
        "Dokumenttitler gengives som i kilden."
    )
    body.append(
        f'<p style="color:#777;font-size:12px;margin-top:24px">{e(footer)} '
        f'<a href="{e(settings_url, quote=True)}">Skift notifikationsindstillinger</a>.</p>'
    )
    text += [footer, f"Skift notifikationsindstillinger: {settings_url}"]
    page = (
        '<!doctype html><html lang="da"><head><meta charset="utf-8"><title>'
        + e(subject)
        + '</title></head><body style="font-family:Arial,Helvetica,sans-serif;font-size:14px;line-height:1.45;color:#1f2933;max-width:680px;margin:0 auto;padding:16px">'
        + f'<h1 style="font-size:20px">Daglig oversigt · {e(danish_date(day))}</h1>'
        + "".join(body)
        + "</body></html>"
    )
    return subject, page, "\n".join(text).strip() + "\n"


def digest_key(user_id, day):
    return f"digest-{user_id}-{day.isoformat()}"


def build_digests(conn, settings: MailSettings, day: date, production_run=None):
    """Create at most one digest per user and day. Returns a summary without personal data."""
    if settings.mode == "off":
        return {"mode": "off", "digests": 0}
    users, handled, lookup = collect_items(conn)
    notes = coverage(conn)
    created = skipped = consumed = 0
    for user in sorted(handled, key=str):
        cases = users.get(user, {})
        recipient = conn.execute("SELECT monitor.recipient_email(%s)", (user,)).fetchone()[0]
        with conn.transaction():
            exists = conn.execute(
                """SELECT notification_id FROM monitor.notification
                   WHERE kind='digest' AND user_id=%s AND digest_day=%s""",
                (user, day),
            ).fetchone()
            if exists:
                skipped += 1  # Today's digest is fixed. Remaining changes wait for tomorrow.
                continue
            if not cases:
                # Only filtered changes: record them as handled. No mail on a day without news.
                consumed += len(handled[user])
                _mark_without_mail(conn, user, handled[user])
                continue
            if not recipient:
                continue
            subject, page, text = render_digest(cases, lookup, settings, day, notes)
            status = "pending" if settings.mode == "send" else "dry_run"
            nid = conn.execute(
                """INSERT INTO monitor.notification(user_id,kind,digest_day,idempotency_key,recipient,subject,
                     html,body_text,status,production_run)
                   VALUES (%s,'digest',%s,%s,%s,%s,%s,%s,%s,%s) RETURNING notification_id""",
                (user, day, digest_key(user, day), recipient, subject, page, text, status, production_run),
            ).fetchone()[0]
            with conn.cursor() as cur:
                cur.executemany(
                    """INSERT INTO monitor.notification_item(notification_id,user_id,case_id,change_row)
                       VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                    [(nid, user, case_id, row) for case_id, row in sorted(handled[user])],
                )
            created += 1
    return {"mode": settings.mode, "digests": created, "already_sent_today": skipped, "filtered": consumed}



def _mark_without_mail(conn, user, rows):
    """Changes that the user's filters exclude are recorded as handled, without a message."""
    with conn.cursor() as cur:
        cur.executemany(
            """INSERT INTO monitor.notification_item(notification_id,user_id,case_id,change_row)
               VALUES (NULL,%s,%s,%s) ON CONFLICT DO NOTHING""",
            [(user, case_id, row) for case_id, row in sorted(rows)],
        )
