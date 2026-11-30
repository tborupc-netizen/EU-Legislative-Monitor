"""Collection configuration and publication boundary shared by both backends."""

from dataclasses import dataclass
from typing import Protocol

from .store import Store
from .studies import STUDIES


@dataclass(frozen=True)
class Study:
    celex: str | None
    terms: list[str]
    bodies: list[str]
    com: str | None = None


class CollectionTarget(Protocol):
    def studies(self) -> dict[str, Study]: ...
    def publish(self, state: Store) -> dict: ...


class SQLiteTarget:
    def studies(self):
        return {key: Study(*values) for key, values in STUDIES.items()}

    def publish(self, state):
        # The measurement and pages have already committed to this SQLite store.
        return {}
