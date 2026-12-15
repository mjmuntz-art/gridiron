"""Synthetic fixtures only; no real-player statistics or outcome tuning."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import unittest
from identity import Alias, IdentityIndex, Provenance, Query, Roster, Window

T = datetime(2025, 9, 7, 17, tzinfo=timezone.utc)
C = T - timedelta(hours=1)
P1 = "00-0000001"
P2 = "00-0000002"
def evidence(tag="source", available=C-timedelta(days=1)):
    return Provenance("https://example.org/"+tag, sha256(tag.encode()).hexdigest(),
                      T+timedelta(days=1), available,
                      "synthetic publication proof" if available is not None else None, "1","1")
W = Window(C-timedelta(days=7))
A = Alias("sportsbook","key",P1,"Alex Example Jr.","event",W,evidence())
R = Roster("game",P1,"CHI",W,evidence("roster"))
Q = Query("sportsbook","key","Alex Example Jr.","game","event","CHI",T,C,P1)

def index(aliases=(A,), rosters=(R,), events=None):
    return IdentityIndex(aliases, rosters, {"event":"game"} if events is None else events)

class IdentityTests(unittest.TestCase):
    def test_valid(self):
        r=index().resolve(Q)
        self.assertEqual((r.status,r.gsis_id,len(r.evidence)),("matched",P1,2))
    def test_punctuation(self):
        self.assertEqual(index().resolve(replace(Q,label="Alex Example, Jr")).status,"matched")
    def test_suffix_not_inferred(self):
        self.assertEqual(index().resolve(replace(Q,label="Alex Example")).status,"label_unverified")
    def test_explicit_suffix_alias(self):
        self.assertEqual(index((A,replace(A,label="Alex Example"))).resolve(replace(Q,label="Alex Example")).status,"matched")
    def test_name_only(self):
        self.assertEqual(index().resolve(replace(Q,external_id=None)).status,"missing_external_id")
    def test_same_name_distinct_id(self):
        b=replace(A,external_id="other",gsis_id=P2)
        r=replace(R,gsis_id=P2)
        result=index((A,b),(R,r)).resolve(replace(Q,external_id="other",expected_gsis=P2))
        self.assertEqual(result.gsis_id,P2)
    def test_key_collision(self):
        self.assertEqual(index((A,replace(A,gsis_id=P2))).resolve(Q).status,"alias_ambiguous")
    def test_expected_id_conflict(self):
        self.assertEqual(index().resolve(replace(Q,expected_gsis=P2)).status,"canonical_id_conflict")
    def test_event_mismatch(self):
        self.assertEqual(index(events={"event":"other"}).resolve(Q).status,"event_unverified")
    def test_event_missing(self):
        self.assertEqual(index().resolve(replace(Q,event_id=None)).status,"event_unverified")
    def test_event_scope(self):
        self.assertEqual(index((replace(A,event_id="other"),)).resolve(Q).status,"alias_missing")
    def test_duplicate_is_deterministic(self):
        self.assertEqual(index((A,A),(R,R)).resolve(Q),index().resolve(Q))
    def test_cardinality(self):
        queries=[Q,replace(Q,external_id=None),Q]
        self.assertEqual([r.status for r in index().resolve_many(queries)],["matched","missing_external_id","matched"])
    def test_traded_player(self):
        old=replace(R,team="DET",effective=Window(W.start,C-timedelta(days=1)))
        self.assertEqual(index(rosters=(old,R)).resolve(Q).status,"matched")
        self.assertEqual(index(rosters=(old,R)).resolve(replace(Q,team="DET")).status,"team_conflict")
    def test_roster_conflict(self):
        self.assertEqual(index(rosters=(R,replace(R,team="DET"))).resolve(Q).status,"roster_ambiguous")
    def test_future_roster(self):
        r=replace(R,effective=Window(C+timedelta(minutes=1)))
        self.assertEqual(index(rosters=(r,)).resolve(Q).status,"roster_not_available")
    def test_future_alias(self):
        a=replace(A,effective=Window(C+timedelta(minutes=1)))
        self.assertEqual(index((a,)).resolve(Q).status,"alias_not_available")
    def test_unknown_availability(self):
        self.assertEqual(index((replace(A,provenance=evidence(available=None)),)).resolve(Q).status,"alias_not_available")
    def test_post_cutoff_publication(self):
        self.assertEqual(index(rosters=(replace(R,provenance=evidence(available=C+timedelta(seconds=1))),)).resolve(Q).status,"roster_not_available")
    def test_future_conflict_not_visible(self):
        b=replace(A,gsis_id=P2,provenance=evidence(available=C+timedelta(seconds=1)))
        self.assertEqual(index((b,A)).resolve(Q),index().resolve(Q))
    def test_unknown_effective(self):
        self.assertEqual(index((replace(A,effective=Window(None)),)).resolve(Q).status,"alias_effective_unknown")
        self.assertEqual(index(rosters=(replace(R,effective=Window(None)),)).resolve(Q).status,"roster_effective_unknown")
    def test_interval_exclusive_end(self):
        self.assertEqual(index(rosters=(replace(R,effective=Window(W.start,T)),)).resolve(Q).status,"roster_not_available")
    def test_cutoff_at_kickoff(self):
        self.assertEqual(index().resolve(replace(Q,cutoff=T)).status,"invalid_cutoff")
    def test_naive_cutoff(self):
        self.assertEqual(index().resolve(replace(Q,cutoff=C.replace(tzinfo=None))).status,"invalid_cutoff")
    def test_missing_roster(self):
        self.assertEqual(index(rosters=()).resolve(Q).status,"roster_not_available")
    def test_canonical_alias_constraint(self):
        with self.assertRaises(ValueError):
            replace(A,namespace="gsis")
    def test_missing_provider_event(self):
        with self.assertRaises(ValueError):
            replace(A,event_id=None)

class ProvenanceTests(unittest.TestCase):
    def test_hash(self):
        self.assertTrue(evidence().verifies(b"source"))
        self.assertFalse(evidence().verifies(b"tampered"))
    def test_unknown_availability(self):
        self.assertFalse(evidence(available=None).available_by(C))
    def test_provenance_requires_proof(self):
        with self.assertRaises(ValueError):
            replace(evidence(),availability_evidence=None)
    def test_retrieval_is_not_publication(self):
        p=evidence(available=None)
        self.assertFalse(p.available_by(T+timedelta(days=2)))
    def test_bad_hash(self):
        with self.assertRaises(ValueError):
            replace(evidence(),sha256_hex="invalid")
    def test_future_availability_invalid(self):
        with self.assertRaises(ValueError):
            replace(evidence(),available_at=T+timedelta(days=2))
    def test_cutoff_inclusive(self):
        self.assertTrue(evidence(available=C).available_by(C))
    def test_invalid_interval(self):
        with self.assertRaises(ValueError):
            Window(T,T)

if __name__ == "__main__":
    unittest.main(verbosity=2)
