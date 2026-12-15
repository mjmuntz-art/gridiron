import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from datetime import timedelta
from test_identity import C,T,A,R,Q
from crosswalk import SnapshotStore,event_from_receipt,verify_event,resolve_with_event,partition_ids,replay_archived_audit

class CrosswalkTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store=SnapshotStore(self.tmp.name,10000)
        self.surl="https://schedule.example/game"
        self.purl="https://provider.example/event"
        self.urls={"schedule":{self.surl},"provider":{self.purl}}
        self.s={"game_id":"game","away":"DET","home":"CHI","kickoff":T.isoformat()}
        self.p={"event_id":"event","away":"DET","home":"CHI","kickoff":T.isoformat()}
    def event(self,role,payload=None,observed=C):
        obj=payload or (self.s if role=="schedule" else self.p)
        src=self.surl if role=="schedule" else self.purl
        receipt=self.store.put(src,json.dumps(obj,sort_keys=True).encode(),observed)
        return event_from_receipt(self.store,receipt,C,role,self.urls)
    def test_snapshot_roundtrip(self):
        x=self.store.put(self.surl,b"abc",C)
        self.assertEqual(self.store.read(x.digest),b"abc")
        self.assertEqual(self.store.put(self.surl,b"abc",C),x)
    def test_tamper(self):
        x=self.store.put(self.surl,b"abc",C)
        (Path(self.tmp.name)/x.digest).write_bytes(b"bad")
        with self.assertRaises(ValueError): self.store.read(x.digest)
    def test_budget(self):
        s=SnapshotStore(self.tmp.name,3)
        s.put(self.surl,b"abc",C)
        s.put(self.surl,b"abc",C)
        with self.assertRaises(ValueError): s.put(self.surl,b"d",C)
    def test_invalid_key(self):
        with self.assertRaises(ValueError): self.store.read("../unsafe")
    def test_no_backdate(self):
        with self.assertRaises(ValueError): self.event("schedule",self.s|{"published":C.isoformat()},C+timedelta(seconds=1))
    def test_bad_source(self):
        x=self.store.put("https://untrusted.example",json.dumps(self.s).encode(),C)
        with self.assertRaises(ValueError): event_from_receipt(self.store,x,C,"schedule",self.urls)
    def test_verified_match(self):
        s,p=self.event("schedule"),self.event("provider")
        r=resolve_with_event(Q,[A],[R],[s],[p])
        self.assertEqual(r.status,"matched")
        self.assertEqual(len(r.evidence),4)
    def test_wrong_kickoff(self):
        s,p=self.event("schedule"),self.event("provider",self.p|{"kickoff":(T+timedelta(minutes=1)).isoformat()})
        self.assertEqual(verify_event(Q,[s],[p])[0],"event_conflict")
    def test_wrong_team(self):
        s,p=self.event("schedule"),self.event("provider",self.p|{"home":"GB"})
        self.assertEqual(verify_event(Q,[s],[p])[0],"event_conflict")
    def test_wrong_query(self):
        s,p=self.event("schedule"),self.event("provider")
        self.assertEqual(verify_event(replace(Q,team="BUF"),[s],[p])[0],"query_event_conflict")
    def test_ambiguous_schedule(self):
        s=self.event("schedule");s2=self.event("schedule",self.s|{"away":"GB"})
        self.assertEqual(verify_event(Q,[s,s2],[self.event("provider")])[0],"event_missing_or_ambiguous")
    def test_independence(self):
        s,p=self.event("schedule"),self.event("provider")
        self.assertEqual(verify_event(Q,[s],[replace(p,proof=s.proof)])[0],"event_sources_not_independent")
    def test_no_alias_from_event(self):
        self.assertEqual(resolve_with_event(Q,[],[R],[self.event("schedule")],[self.event("provider")]).status,"alias_missing")
    def test_unknown_alias_availability(self):
        a=replace(A,provenance=replace(A.provenance,available_at=None,availability_evidence=None))
        self.assertEqual(resolve_with_event(Q,[a],[R],[self.event("schedule")],[self.event("provider")]).status,"alias_not_available")
    def test_legacy_ids(self):
        self.assertEqual(partition_ids(["00-0000001","OLD123",None,""]),{"canonical":["00-0000001"],"legacy":["OLD123"],"missing":2})
    def test_replay_does_not_promote(self):
        r={"pick_id":"p","gsis_id":"00-0000001","normalized_label_candidate_ids":["OLD1"],
           "event_status":"retrospective_event_match","roster_team_status":"match","identity_diagnostic":"label_maps_to_other_id"}
        x=replay_archived_audit({"audit":{"excluded_rows":[r]}})[0]
        self.assertEqual(x["status"],"retrospective_candidate")
        self.assertFalse(x["pregame_qualified"])
