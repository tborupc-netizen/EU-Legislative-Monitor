"""Folketingets åbne data (ODA) for the address of a case's status sheet (statusblad) on eu.dk.

eu.dk names a Commission proposal's status sheet by the Folketing session (samling) it is registered
in: https://www.eu.dk/samling/20261/kommissionsforslag/kom(2026)0590/index.htm. The session cannot be
derived from the COM number or its date (KOM(2026) 0590 of 9 September 2026 is in 20261), and eu.dk
answers automated reads with a browser challenge. ODA's "Sag" entity of type 7 (Kommissionsforslag)
gives the session as Periode.kode and the short Danish title of the status sheet as titelkort
("Forslag til FORORDNING om offentlige udbud"), which the case page uses as its heading:

  GET https://oda.ft.dk/api/Sag?$format=json&$filter=typeid eq 7 and nummer eq 'KOM (2026) 0590'
      &$expand=Periode&$select=id,nummer,titelkort,Periode/kode

One request per case and run. Exactly one matching case gives the address; none or several give no
address and a check, never a guess. eu.dk is never requested: the address is only linked.
"""

import os
import re
from urllib.parse import quote

from ..model import Evidence

SOURCE = "ft_oda"
ROOT = "https://oda.ft.dk/api/Sag"
EU_DK = "https://www.eu.dk/samling/{session}/kommissionsforslag/kom({year}){number:04d}/index.htm"
COMMISSION = re.compile(r"COM (\d{1,4})/(\d{4}) (FINAL|UNSPECIFIED)")
SESSION = re.compile(r"\d{4}[12]")
MAX_TITLE = 300


def enabled(env=None):
    """On unless MONITOR_FT_MODE is "off"."""
    return (os.environ if env is None else env).get("MONITOR_FT_MODE", "live").strip().lower() != "off"


def ft_number(commission_reference):
    """"COM 590/2026 FINAL" -> ("KOM (2026) 0590", 2026, 590); None for anything else (JOIN, SWD)."""
    m = COMMISSION.fullmatch((commission_reference or "").strip().upper())
    if not m:
        return None
    number, year = int(m[1]), int(m[2])
    return f"KOM ({year}) {number:04d}", year, number


def query_url(ft):
    flt = f"typeid eq 7 and nummer eq '{ft}'"
    return (ROOT + "?$format=json&$filter=" + quote(flt, safe="'()")
            + "&$expand=Periode&$select=id,nummer,titelkort,Periode/kode")


def status_url(session, year, number):
    if not SESSION.fullmatch(session or ""):
        return None
    return EU_DK.format(session=session, year=year, number=number)


def short_title(value):
    """ODA's titelkort as written, with whitespace (ODA has trailing blanks and line breaks) collapsed."""
    text = " ".join(str(value or "").split())
    return text[:MAX_TITLE] if text else None


def project(batch, payload, case, commission_reference, url):
    """Record the status sheet address on the case when ODA names exactly one case for the number."""
    ft, year, number = ft_number(commission_reference)
    rows = [r for r in (payload or {}).get("value") or [] if (r.get("nummer") or "").strip() == ft]
    sessions = sorted({(r.get("Periode") or {}).get("kode") for r in rows})
    if len(rows) != 1 or len(sessions) != 1:
        batch.check(SOURCE, url, "not_found" if not rows else "ambiguous", case=case, number=ft,
                    cases=len(rows), sessions=[s for s in sessions if s])
        return None
    link = status_url(sessions[0], year, number)
    if not link:
        batch.check(SOURCE, url, "failed", case=case, number=ft, error=f"Unexpected session {sessions[0]!r}")
        return None
    ev = Evidence(SOURCE, url, f"Sag {rows[0].get('id')}", f"{ft} is registered in session {sessions[0]}")
    facts = {"ft_case_number": ft, "ft_session": sessions[0], "eu_dk_status_url": link}
    title = short_title(rows[0].get("titelkort"))
    if title:
        facts["ft_title"] = title
    batch.add("case", case, ev, **facts)
    batch.check(SOURCE, url, "parsed", case=case, number=ft, session=sessions[0])
    return link


def collect(batch, client, case, commission_reference):
    """One ODA lookup for the case's Commission proposal. A case without a COM number is skipped."""
    parts = ft_number(commission_reference)
    if not parts:
        return None
    url = query_url(parts[0])
    return project(batch, client.json(SOURCE, url), case, commission_reference, url)
