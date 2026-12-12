"""PremiseWire value types. Use parse() or load_packet() at trust boundaries."""

from dataclasses import dataclass


class WireError(ValueError):
    """A malformed document or an inconsistent handoff."""


@dataclass(frozen=True, slots=True)
class Rule:
    id: str
    head: str
    body: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Policy:
    name: str
    sources: dict[str, tuple[str, ...]]
    rules: tuple[Rule, ...]


@dataclass(frozen=True, slots=True)
class Event:
    agent: str
    seq: int
    kind: str
    value: str
    evidence: str
    prev: str

    @property
    def id(self) -> str:
        return f"{self.agent}:{self.seq}"
