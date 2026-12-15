"""GPAI Phase 1A: explicit evidence, identity and as-of eligibility.

No network calls, no production dependencies, no outcome-derived features.
All records remain immutable; a resolution never invents an alias or roster.
"""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
import re
import unicodedata
from typing import Iterable

GSIS = re.compile(r"^\d{2}-\d{7}$")
DIGEST = re.compile(r"^[a-f0-9]{64}$")

def aware(value):
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None

def utc(value):
    if not aware(value):
        raise ValueError("timezone-aware timestamp required")
    return value.astimezone(timezone.utc)

def normalize(label):
    # Retain suffix tokens; Junior and Jr are NOT inferred aliases.
    return "".join(c for c in unicodedata.normalize("NFKC", label).casefold() if c.isalnum())

@dataclass(frozen=True)
class Provenance:
    source_url: str
    sha256_hex: str
    retrieved_at: datetime
    available_at: datetime | None
    availability_evidence: str | None
    schema_version: str
    transform_version: str

    def __post_init__(self):
        if not self.source_url.startswith("https://") or not DIGEST.fullmatch(self.sha256_hex):
            raise ValueError("invalid source or digest")
        if not self.schema_version.strip() or not self.transform_version.strip():
            raise ValueError("versions required")
        utc(self.retrieved_at)
        if self.available_at is not None:
            if utc(self.available_at) > utc(self.retrieved_at):
                raise ValueError("availability after retrieval")
            if not self.availability_evidence or not self.availability_evidence.strip():
                raise ValueError("availability evidence required")

    def verifies(self, content: bytes):
        return sha256(content).hexdigest() == self.sha256_hex

    def available_by(self, cutoff):
        utc(cutoff)
        return self.available_at is not None and utc(self.available_at) <= utc(cutoff)

@dataclass(frozen=True)
class Window:
    start: datetime | None
    end: datetime | None = None

    def __post_init__(self):
        if self.start is not None:
            utc(self.start)
        if self.end is not None:
            utc(self.end)
        if self.start is not None and self.end is not None and utc(self.end) <= utc(self.start):
            raise ValueError("invalid effective interval")

    def includes(self, moment):
        utc(moment)
        return self.start is not None and utc(self.start) <= utc(moment) and (self.end is None or utc(moment) < utc(self.end))

@dataclass(frozen=True)
class Alias:
    namespace: str
    external_id: str
    gsis_id: str
    label: str
    event_id: str | None
    effective: Window
    provenance: Provenance

    def __post_init__(self):
        if not GSIS.fullmatch(self.gsis_id) or not all(x.strip() for x in (self.namespace, self.external_id, self.label)):
            raise ValueError("invalid alias")
        if self.namespace == "sportsbook" and not self.event_id:
            raise ValueError("sportsbook alias requires event scope")
        if self.namespace == "gsis" and self.external_id != self.gsis_id:
            raise ValueError("canonical ID conflicts with alias")

@dataclass(frozen=True)
class Roster:
    game_id: str
    gsis_id: str
    team: str
    effective: Window
    provenance: Provenance

    def __post_init__(self):
        if not GSIS.fullmatch(self.gsis_id) or not self.game_id.strip() or not self.team.strip():
            raise ValueError("invalid roster")

@dataclass(frozen=True)
class Query:
    namespace: str
    external_id: str | None
    label: str
    game_id: str
    event_id: str | None
    team: str
    kickoff: datetime
    cutoff: datetime
    expected_gsis: str | None = None

@dataclass(frozen=True)
class Resolution:
    status: str
    gsis_id: str | None = None
    evidence: tuple[str, ...] = ()

class IdentityIndex:
    def __init__(self, aliases: Iterable[Alias], rosters: Iterable[Roster], events: dict[str, str]):
        self.aliases = {}
        self.rosters = {}
        self.events = dict(events)
        for row in set(aliases):
            self.aliases.setdefault((row.namespace, row.external_id), []).append(row)
        for row in set(rosters):
            self.rosters.setdefault((row.game_id, row.gsis_id), []).append(row)

    def resolve(self, q: Query):
        if not aware(q.cutoff) or not aware(q.kickoff) or utc(q.cutoff) >= utc(q.kickoff):
            return Resolution("invalid_cutoff")
        if not q.external_id or not q.external_id.strip():
            return Resolution("missing_external_id")
        if not q.team.strip() or not q.game_id.strip() or not normalize(q.label):
            return Resolution("missing_context")
        if q.event_id is not None and self.events.get(q.event_id) != q.game_id:
            return Resolution("event_unverified")
        if q.namespace == "sportsbook" and not q.event_id:
            return Resolution("event_unverified")
        if q.expected_gsis is not None and not GSIS.fullmatch(q.expected_gsis):
            return Resolution("invalid_expected_id")
        rows = self.aliases.get((q.namespace, q.external_id), [])
        scoped = [r for r in rows if r.event_id is None or r.event_id == q.event_id]
        if q.namespace == "sportsbook":
            scoped = [r for r in scoped if r.event_id == q.event_id]
        if not scoped:
            return Resolution("alias_missing")
        # Unknown effective time on a potentially competing available mapping
        # cannot be assumed to be inactive. Future publications are not features.
        visible = [r for r in scoped if r.provenance.available_by(q.cutoff)]
        if any(r.effective.start is None for r in visible):
            return Resolution("alias_effective_unknown")
        eligible = [r for r in visible if r.effective.includes(q.kickoff) and r.effective.start <= q.cutoff]
        if not eligible:
            return Resolution("alias_not_available")
        ids = {r.gsis_id for r in eligible}
        if len(ids) != 1:
            return Resolution("alias_ambiguous")
        player = next(iter(ids))
        if q.expected_gsis is not None and q.expected_gsis != player:
            return Resolution("canonical_id_conflict")
        names = [r for r in eligible if normalize(r.label) == normalize(q.label)]
        if not names:
            return Resolution("label_unverified")
        rosters = self.rosters.get((q.game_id, player), [])
        visible_rosters = [r for r in rosters if r.provenance.available_by(q.cutoff)]
        if any(r.effective.start is None for r in visible_rosters):
            return Resolution("roster_effective_unknown")
        usable = [r for r in visible_rosters if r.effective.includes(q.kickoff) and r.effective.start <= q.cutoff]
        if not usable:
            return Resolution("roster_not_available")
        teams = {r.team for r in usable}
        if len(teams) != 1:
            return Resolution("roster_ambiguous")
        if q.team not in teams:
            return Resolution("team_conflict")
        sources = {r.provenance.sha256_hex for r in eligible + usable}
        return Resolution("matched", player, tuple(sorted(sources)))

    def resolve_many(self, queries):
        # Exactly one result per input in the original order, including duplicates.
        return [self.resolve(q) for q in queries]
