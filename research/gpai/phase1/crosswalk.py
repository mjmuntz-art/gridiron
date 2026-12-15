"""Phase 1A.3: bounded source snapshots and explicit event crosswalk.

Canonical names are diagnostic, not identity proof. A verified result requires
independent event records plus an explicit provider-player alias and roster.
This module does not establish the authenticity of an arbitrary source URL.
Only a trusted capture adapter may supply the recorded observation timestamp.
"""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import json
import os
import tempfile
from identity import GSIS, DIGEST, aware, utc, Provenance, IdentityIndex, Resolution, Query, Alias

@dataclass(frozen=True)
class Snapshot:
    source: str
    digest: str
    size: int
    observed_at: datetime

class SnapshotStore:
    """Single-writer content-addressed store; no remote writes or retention charges.
    Existing objects are never overwritten, and every read verifies bytes.
    The caller must supply a persistent root for durability across processes.
    """
    def __init__(self, root, budget_bytes=256_000_000):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True)
        if budget_bytes<=0: raise ValueError("positive budget required")
        self.budget=budget_bytes

    def put(self, source, content, observed_at):
        if not source.startswith("https://"): raise ValueError("HTTPS source required")
        utc(observed_at)
        if not isinstance(content, bytes): raise TypeError("bytes required")
        digest=sha256(content).hexdigest()
        path=self.root/digest
        if path.exists():
            if self.read(digest)!=content: raise ValueError("existing object mismatch")
        else:
            used=sum(p.stat().st_size for p in self.root.iterdir() if DIGEST.fullmatch(p.name) and p.is_file())
            if used+len(content)>self.budget: raise ValueError("snapshot byte budget exceeded")
            # Exclusive creation; single writer; no overwrite of existing objects.
            fd,tmp=tempfile.mkstemp(dir=self.root)
            try:
                with os.fdopen(fd,"wb") as f:
                    f.write(content); f.flush(); os.fsync(f.fileno())
                os.link(tmp,path)
            finally:
                os.unlink(tmp)
        return Snapshot(source,digest,len(content),utc(observed_at))

    def read(self,digest):
        if not DIGEST.fullmatch(digest): raise ValueError("invalid object key")
        data=(self.root/digest).read_bytes()
        if sha256(data).hexdigest()!=digest: raise ValueError("snapshot hash mismatch")
        return data

    def verified_provenance(self, receipt, cutoff, schema="event_v1"):
        # Observation proves only the exact captured bytes existed at observation.
        # A source's self-reported earlier timestamp does not backdate availability.
        utc(cutoff)
        if receipt.observed_at>utc(cutoff): raise ValueError("post-cutoff observation")
        data=self.read(receipt.digest)
        if len(data)!=receipt.size: raise ValueError("snapshot size mismatch")
        return Provenance(receipt.source,receipt.digest,receipt.observed_at,receipt.observed_at,
                          "trusted capture receipt: exact bytes observed at timestamp",schema,"crosswalk_v1")

@dataclass(frozen=True)
class Event:
    source_role: str
    game_id: str
    provider_event_id: str | None
    away: str
    home: str
    kickoff: datetime
    proof: Provenance

def event_from_receipt(store,receipt,cutoff,role,allowed_urls):
    # Source role allowlist is supplied by the trusted adapter configuration,
    # not derived from arbitrary incoming event payloads.
    if role not in ("schedule","provider") or receipt.source not in allowed_urls.get(role,set()):
        raise ValueError("source not authorized for role")
    proof=store.verified_provenance(receipt,cutoff)
    x=json.loads(store.read(receipt.digest))
    required={"game_id","away","home","kickoff"} if role=="schedule" else {"event_id","away","home","kickoff"}
    if not required.issubset(x) or not all(isinstance(x[k],str) and x[k].strip() for k in required):
        raise ValueError("invalid event payload")
    kickoff=utc(datetime.fromisoformat(x["kickoff"]))
    if x["away"]==x["home"]: raise ValueError("duplicate teams")
    return Event(role,x.get("game_id","") if role=="schedule" else "",x.get("event_id") if role=="provider" else None,
                 x["away"],x["home"],kickoff,proof)

def verify_event(q,schedules,providers):
    if not aware(q.cutoff) or not aware(q.kickoff) or utc(q.cutoff)>=utc(q.kickoff):
        return "invalid_cutoff",()
    s=set(e for e in schedules if e.source_role=="schedule" and e.game_id==q.game_id and e.proof.available_by(q.cutoff))
    p=set(e for e in providers if e.source_role=="provider" and e.provider_event_id==q.event_id and e.proof.available_by(q.cutoff))
    if len(s)!=1 or len(p)!=1: return "event_missing_or_ambiguous",()
    x,y=next(iter(s)),next(iter(p))
    if x.proof.source_url==y.proof.source_url or x.proof.sha256_hex==y.proof.sha256_hex:
        return "event_sources_not_independent",()
    if (x.away,x.home,x.kickoff)!=(y.away,y.home,y.kickoff):
        return "event_conflict",()
    if utc(q.kickoff)!=utc(x.kickoff) or q.team not in (x.away,x.home):
        return "query_event_conflict",()
    return "matched",tuple(sorted((x.proof.sha256_hex,y.proof.sha256_hex)))

def resolve_with_event(q,aliases,rosters,schedules,providers):
    status,proof=verify_event(q,schedules,providers)
    if status!="matched": return Resolution(status)
    r=IdentityIndex(aliases,rosters,{q.event_id:q.game_id}).resolve(q)
    return Resolution(r.status,r.gsis_id,tuple(sorted(set(proof+r.evidence)))) if r.status=="matched" else r

def partition_ids(values):
    canonical=set(); legacy=set(); missing=0
    for v in values:
        if v is None or not str(v).strip(): missing+=1
        elif GSIS.fullmatch(str(v)): canonical.add(str(v))
        else: legacy.add(str(v))
    return {"canonical":sorted(canonical),"legacy":sorted(legacy),"missing":missing}

def replay_archived_audit(report):
    """Retrospective candidates only; do not upgrade unknown historical availability."""
    rows=report["audit"]["excluded_rows"]
    out=[]
    for r in rows:
        ids=partition_ids(r["normalized_label_candidate_ids"])
        status="retrospective_candidate" if (GSIS.fullmatch(r["gsis_id"]) and
            r["event_status"]=="retrospective_event_match" and r["roster_team_status"]=="match") else "unresolved"
        out.append({"pick_id":r["pick_id"],"gsis_id":r["gsis_id"],"diagnostic":r["identity_diagnostic"],
                    "candidate_ids":ids,"status":status,
                    "pregame_qualified":False,"reason":"historical availability and independent provider alias not established"})
    if len({r["pick_id"] for r in out})!=len(out): raise ValueError("duplicate pick")
    return out

def main():
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--audit",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    raw=a.audit.read_bytes()
    rows=replay_archived_audit(json.loads(raw))
    from collections import Counter
    result={"archived_audit_sha256":sha256(raw).hexdigest(),"rows":len(rows),
            "diagnostics":dict(Counter(r["diagnostic"] for r in rows)),
            "statuses":dict(Counter(r["status"] for r in rows)),
            "qualified":sum(r["pregame_qualified"] for r in rows),"records":rows}
    a.output.write_text(json.dumps(result,indent=2)+"\n")
    print("CROSSWALK REPLAY "+json.dumps(result,separators=(",",":")),flush=True)
if __name__=="__main__": main()
