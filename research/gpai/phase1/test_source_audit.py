import unittest
import pandas as pd
from source_audit import name_index, diagnose, roster_coverage
class AuditTests(unittest.TestCase):
    def test_collision_and_suffix(self):
        p=pd.DataFrame([{"gsis_id":"a","display_name":"Sam Example"},{"gsis_id":"b","display_name":"Sam Example"}])
        n=name_index(p)
        self.assertEqual(diagnose("Sam Example","a",n,{"a","b"}),"name_collision")
        self.assertEqual(diagnose("Sam Example Jr.","a",n,{"a","b"}),"label_absent")
    def test_conflict_and_missing(self):
        n={"same":{"b"}}
        self.assertEqual(diagnose("Same","a",n,{"a","b"}),"label_maps_to_other_id")
        self.assertEqual(diagnose("Same","a",n,{"b"}),"canonical_id_absent")
    def test_roster_count_and_no_asof_claim(self):
        r=pd.DataFrame({"season":[2020]*4,"week":[1]*4,"team":["CHI","DET","CHI","CHI"],"gsis_id":["a","a","b",None]})
        c=roster_coverage(r,2020,{"a"})
        self.assertEqual((c["rows"],c["missing_gsis_rows"],c["gsis_rows_in_canonical"],c["multi_team_week_ids"],c["pregame_qualified_rows"]),(4,1,2,1,0))
