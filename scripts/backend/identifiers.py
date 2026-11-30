"""Mirror of monitor.normalize_identifier(). Input is data: it never becomes a URL or SQL text.

Supported forms: 2023/0156(COD), COD/2023/0156, 2023/0156/COD, 2023_156, COM(2023) 258 final,
KOM(2023) 258 endelig, COM/2023/0258/FIN, CELEX:52023PC0258 and EUR-Lex/Law Tracker links.
"""

import re
from dataclasses import dataclass

TYPES = "COD|CNS|APP|NLE|SYN|AVC|ACI|BUD|DEC|INI|INL|RSP|DEA|RPS|REG|IMM|COS|DCE|RSO|BUI|INS"
URL = re.compile(
    r"https://(eur-lex\.europa\.eu|law-tracker\.europa\.eu)(/[A-Za-z0-9/_.()-]*)"
    r"(\?[A-Za-z0-9=&%:._()+-]*)?(#[A-Za-z0-9_-]*)?",
    re.IGNORECASE,
)


class InvalidIdentifier(ValueError):
    pass


@dataclass(frozen=True)
class Identifier:
    scheme: str
    value: str


def _ref(year, number):
    return f"{year}_{int(number)}"


def normalize(raw: str) -> Identifier:
    text = (raw or "").strip()
    if not text or len(text) > 400:
        raise InvalidIdentifier("Ugyldigt sagsnummer")
    if re.match(r"[a-z][a-z0-9+.-]*:", text, re.IGNORECASE) and not re.match(
        r"(celex|com|kom|procedure):", text, re.IGNORECASE
    ):
        m = URL.fullmatch(text)
        if not m:
            raise InvalidIdentifier("Ugyldigt sagsnummer")
        host, path, query = m[1].lower(), m[2], m[3]
        if host == "law-tracker.europa.eu":
            p = re.fullmatch(r"/procedure/([0-9]{4})_([0-9]{1,4})/?", path)
            if not p:
                raise InvalidIdentifier("Ugyldigt sagsnummer")
            return Identifier("procedure_ref", _ref(p[1], p[2]))
        p = re.fullmatch(r"/procedure/[a-z]{2}/([0-9]{4})_([0-9]{1,4})/?", path, re.IGNORECASE)
        if p:
            return Identifier("procedure_ref", _ref(p[1], p[2]))
        if not re.fullmatch(r"/legal-content/[a-z]{2}/(txt|all|his|auto)/?", path, re.IGNORECASE) or not query:
            raise InvalidIdentifier("Ugyldigt sagsnummer")
        u = re.search(r"[?&]uri=([^&]+)", query, re.IGNORECASE)
        if not u:
            raise InvalidIdentifier("Ugyldigt sagsnummer")
        text = u[1].upper().replace("%3A", ":").replace("%28", "(").replace("%29", ")")
    t = re.sub(r"\s+", " ", text.upper())
    if m := re.fullmatch(r"([0-9]{4})/([0-9]{1,4}) ?\(([A-Z]{2,5})\)", t):
        return Identifier("procedure", f"{m[1]}/{int(m[2]):04d}({m[3]})")
    if m := re.fullmatch(rf"({TYPES})[ /-]?([0-9]{{4}})[ /-]([0-9]{{1,4}})", t):
        return Identifier("procedure", f"{m[2]}/{int(m[3]):04d}({m[1]})")
    if m := re.fullmatch(rf"([0-9]{{4}})[ /]([0-9]{{1,4}})[ /]({TYPES})", t):
        return Identifier("procedure", f"{m[1]}/{int(m[2]):04d}({m[3]})")
    if m := re.fullmatch(r"(?:PROCEDURE:)?([0-9]{4})_([0-9]{1,4})", t):
        return Identifier("procedure_ref", _ref(m[1], m[2]))
    if m := re.fullmatch(r"(?:COM|KOM) ?\(([0-9]{4})\) ?([0-9]{1,6})(?: (?:FINAL|ENDELIG|ENDELIGT))?", t):
        return Identifier("COM", f"COM {int(m[2])}/{m[1]} FINAL")
    if m := re.fullmatch(r"(?:COM|KOM)[/:]([0-9]{4})[/:]([0-9]{1,6})(?:[/:](?:FIN|FINAL))?", t):
        return Identifier("COM", f"COM {int(m[2])}/{m[1]} FINAL")
    if m := re.fullmatch(r"COM ([0-9]{1,6})/([0-9]{4}) FINAL", t):
        return Identifier("COM", f"COM {int(m[1])}/{m[2]} FINAL")
    if m := re.fullmatch(r"(?:CELEX: ?)?([0-9]{5}[A-Z]{1,2}[0-9]{4}(?:\([0-9]{1,2}\))?)", t):
        return Identifier("CELEX", m[1])
    raise InvalidIdentifier("Ugyldigt sagsnummer")


def com_alias(value: str) -> str:
    """CELLAR's Commission alias uses a zero-padded number, verified live on 30 November 2026."""
    m = re.fullmatch(r"COM ([0-9]{1,6})/([0-9]{4}) FINAL", value)
    if not m:
        raise InvalidIdentifier("Expected a canonical COM identifier")
    return f"comnat/COM_{m[2]}_{int(m[1]):04d}_FIN"

