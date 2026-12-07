"""Internal time budget of one collection run.

GitHub cancels the production job at its `timeout-minutes`. The budget makes the supplementary
sources (the Austrian EU database, WK lists and the PDF header batch) stop starting new requests in
time, so that publication, the report and the secondary checkpoint copy always have room. Work that
is not started stays in its permanent queue and continues in the next run. Without a budget (Fase 1B,
tests) nothing is limited.
"""

import time

_deadline = None


def start(seconds):
    """Start the budget of this process; None or 0 removes it."""
    global _deadline
    _deadline = time.monotonic() + seconds if seconds else None


def clear():
    start(None)


def remaining():
    return None if _deadline is None else _deadline - time.monotonic()


def expired():
    left = remaining()
    return left is not None and left <= 0


REASON = "Kørslens tidsbudget er brugt; resten af køen fortsætter i næste kørsel"
