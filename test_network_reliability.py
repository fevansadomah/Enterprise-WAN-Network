"""Automated calculation and report tests; all fixtures are synthetic test data."""
import csv
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import network_reliability as nr


def meta(mode="simulation", baseline=True):
    sc=nr.SCENARIOS["1"]
    return {"trial_id":"UNIT-TEST-ONLY","scenario_id":sc["id"],"scenario":sc["title"],
            "source":"BR-USER","destination":"10.20.20.100","clock_mode":mode,
            "started_utc":"2026-01-01T00:00:00+00:00","baseline_verified":baseline,
            "expected_route":sc["expected"]}


def events(*pairs):
    return [{"event":label,"clock_seconds":value} for label,value in pairs]


class ReliabilityTests(unittest.TestCase):
    def test_measured_recovery(self):
        r=nr.summarize_trial(meta(),events(("TRIGGER",10),("TIMEOUT",11),("TIMEOUT",12),("REPLY",14),("PATH_OK",15)))
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r["fault_to_recovery_s"],4)
        self.assertEqual(r["observed_outage_s"],3)
        self.assertEqual(r["detection_delay_s"],1)
        self.assertEqual(r["path_confirmation_delay_s"],5)
        self.assertEqual(r["sample_success_percent"],33.33)

    def test_no_loss_is_not_zero_recovery(self):
        r=nr.summarize_trial(meta(),events(("TRIGGER",1),("REPLY",2),("PATH_OK",3)))
        self.assertEqual(r["status"],"PASS")
        self.assertEqual(r["observed_outcome"],"NO OBSERVED LOSS")
        self.assertIsNone(r["fault_to_recovery_s"])
        self.assertIsNone(r["observed_outage_s"])
        self.assertEqual(r["first_reply_delay_s"],1)

    def test_unrecovered_or_second_outage(self):
        for pairs in [(("TRIGGER",1),("TIMEOUT",2),("PATH_OK",3)),
                      (("TRIGGER",1),("TIMEOUT",2),("REPLY",3),("TIMEOUT",4),("PATH_OK",5))]:
            r=nr.summarize_trial(meta(),events(*pairs))
            self.assertEqual(r["status"],"FAIL")
            self.assertEqual(r["observed_outcome"],"UNRECOVERED AT LAST SAMPLE")

    def test_no_route_evidence(self):
        r=nr.summarize_trial(meta(),events(("TRIGGER",1),("REPLY",2)))
        self.assertEqual(r["status"],"INCOMPLETE")

    def test_path_mismatch(self):
        r=nr.summarize_trial(meta(),events(("TRIGGER",1),("REPLY",2),("PATH_OK",3),("PATH_WRONG",4)))
        self.assertEqual(r["status"],"FAIL")
        self.assertIsNone(r["path_confirmation_delay_s"])

    def test_baseline_blocked_and_aborted(self):
        self.assertEqual(nr.summarize_trial(meta(baseline=False),[])["status"],"BLOCKED")
        self.assertEqual(nr.summarize_trial(meta(),[],aborted=True)["status"],"ABORTED")

    def test_empty_report_and_separate_clocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            out=Path(tmp)
            csv_path, report=nr.generate_report(out)
            self.assertIn("No trials recorded",report.read_text())
            with csv_path.open(encoding="utf-8-sig") as f:
                self.assertEqual(len(list(csv.DictReader(f))),0)
            sim=nr.summarize_trial(meta(),events(("TRIGGER",1),("TIMEOUT",2),("REPLY",5),("PATH_OK",6)),
                                   notes="<script>test fixture only</script>")
            wallmeta={**meta("wall"),"trial_id":"UNIT-WALL"}
            wall=nr.summarize_trial(wallmeta,events(("TRIGGER",1),("TIMEOUT",2),("REPLY",9),("PATH_OK",10)))
            nr.store_result(out,sim);nr.store_result(out,wall)
            _,report=nr.generate_report(out)
            text=report.read_text()
            self.assertIn("8.000 s",text);self.assertIn("4.000 s",text)
            self.assertIn("&lt;script&gt;test fixture only&lt;/script&gt;",text)
            self.assertNotIn("<script>test fixture only</script>",text)

    def test_cli_simulation_trial(self):
        # End-to-end terminal flow with synthetic timestamps. Temporary folder is deleted.
        with tempfile.TemporaryDirectory() as tmp:
            inputs="\n".join(["1","10.20.20.100","s","y","","10","d","11","u","14","p","15","e","s",
                               "ISP-B confirmed in test fixture","","not an actual lab result","q",""])
            proc=subprocess.run([sys.executable,str(Path(nr.__file__)),"--output",tmp],input=inputs,
                                text=True,capture_output=True,timeout=10)
            self.assertEqual(proc.returncode,0,proc.stderr)
            rows=nr.read_results(Path(tmp))
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]["fault_to_recovery_s"],4)
            self.assertEqual(rows[0]["status"],"PASS")
            with (Path(tmp)/"events.csv").open() as f:
                logged=list(csv.DictReader(f))
            self.assertEqual([e["event"] for e in logged],["BASELINE_OK","TRIGGER","TIMEOUT","REPLY","PATH_OK","END"])

if __name__=="__main__":
    unittest.main(verbosity=2)
