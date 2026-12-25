import contextlib
import copy
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import evidence_export  # noqa: E402

SAMPLE = os.path.join(HERE, "sample_events.json")


def sample_events():
    with open(SAMPLE, encoding="utf-8") as handle:
        return json.load(handle)


class EvidenceExportTest(unittest.TestCase):
    def test_report_has_the_expected_fields(self):
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        self.assertEqual(sorted(report), [
            "content_hash", "counts_by_action", "counts_by_outcome",
            "event_count", "events", "period", "report_date"])
        self.assertEqual(report["report_date"], "2026-01-07")
        self.assertEqual(report["event_count"], 4)
        self.assertEqual(report["period"], {
            "first_event": "2026-01-05T08:30:11Z",
            "last_event": "2026-01-06T16:02:55Z"})
        self.assertEqual(report["counts_by_action"], {
            "config.change": 1, "refund.approve": 2, "role.grant": 1})
        self.assertEqual(report["counts_by_outcome"],
                         {"allowed": 3, "denied": 1})
        self.assertEqual([event["id"] for event in report["events"]],
                         ["evt-0001", "evt-0002", "evt-0003", "evt-0004"])

    def test_hash_is_stable(self):
        events = sample_events()
        first = evidence_export.build_report(events, "2026-01-07")
        again = evidence_export.build_report(
            list(reversed(events)), "2026-02-01")
        self.assertEqual(first["content_hash"], again["content_hash"])
        # Pinned: a change to the canonical form shows up here.
        self.assertEqual(
            first["content_hash"],
            "sha256:52c2ecb6f480c5a7249b46bc6bd2998de1d23aa65f72797243bcab9ab9f68e42")

    def test_hash_changes_when_an_event_changes(self):
        events = sample_events()
        before = evidence_export.build_report(events, "2026-01-07")
        events[0]["outcome"] = "denied"
        after = evidence_export.build_report(events, "2026-01-07")
        self.assertNotEqual(before["content_hash"], after["content_hash"])

    def test_verify_detects_an_edited_report(self):
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        self.assertTrue(evidence_export.verify(report))
        edited = copy.deepcopy(report)
        edited["events"][1]["outcome"] = "allowed"
        self.assertFalse(evidence_export.verify(edited))
        dropped = copy.deepcopy(report)
        del dropped["events"][0]
        self.assertFalse(evidence_export.verify(dropped))

    def test_event_with_a_missing_field_is_refused(self):
        events = sample_events()
        del events[0]["actor"]
        with self.assertRaises(ValueError):
            evidence_export.build_report(events, "2026-01-07")

    def test_event_with_an_empty_or_non_text_field_is_refused(self):
        for value in ("", 7, None, ["user-1001"]):
            with self.subTest(value=value):
                events = sample_events()
                events[0]["actor"] = value
                with self.assertRaises(ValueError):
                    evidence_export.build_report(events, "2026-01-07")

    def test_hash_changes_when_an_event_is_added_or_removed(self):
        events = sample_events()
        before = evidence_export.build_report(events, "2026-01-07")
        added = evidence_export.build_report(
            events + [dict(events[0], id="evt-0005")], "2026-01-07")
        removed = evidence_export.build_report(events[1:], "2026-01-07")
        self.assertEqual(
            len({before["content_hash"], added["content_hash"],
                 removed["content_hash"]}), 3)

    def test_events_are_ordered_by_timestamp_then_id(self):
        def event(event_id, timestamp):
            return dict(sample_events()[0], id=event_id, timestamp=timestamp)

        report = evidence_export.build_report([
            event("b", "2026-01-05T09:00:00Z"),
            event("c", "2026-01-05T08:00:00Z"),
            event("a", "2026-01-05T09:00:00Z"),
        ], "2026-01-07")
        self.assertEqual(
            [item["id"] for item in report["events"]], ["c", "a", "b"])
        self.assertEqual(report["period"], {
            "first_event": "2026-01-05T08:00:00Z",
            "last_event": "2026-01-05T09:00:00Z"})

    def test_hash_is_over_canonical_json_in_utf8(self):
        events = [{"timestamp": "2026-01-05T08:30:11Z", "id": "evt-1",
                   "resource": "role/approver", "outcome": "allowed",
                   "actor": "Zo\u00eb", "action": "role.grant"}]
        canonical = (
            '[{"action":"role.grant","actor":"Zo\u00eb","id":"evt-1",'
            '"outcome":"allowed","resource":"role/approver",'
            '"timestamp":"2026-01-05T08:30:11Z"}]')
        self.assertEqual(
            evidence_export.build_report(events, "2026-01-07")["content_hash"],
            "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest())

    def test_markdown_keeps_each_event_in_one_row(self):
        events = sample_events()
        events[0]["resource"] = "refund/a|b\nc"
        report = evidence_export.build_report(events, "2026-01-07")
        lines = evidence_export.render_markdown(report).splitlines()
        rows = lines[lines.index("## Events") + 4:]
        self.assertEqual(len(rows), len(events))
        for row, item in zip(rows, report["events"]):
            self.assertTrue(row.startswith(
                "| %s | %s | " % (item["timestamp"], item["id"])))
        self.assertIn("| refund/a\\|b c |", "\n".join(rows))

    def test_default_date_is_today_in_utc(self):
        # At any moment the date in one of these two zones is not the
        # date in UTC, so a local date would fail in one of the runs.
        script = os.path.join(HERE, "evidence_export.py")
        for zone in ("Etc/GMT+12", "Etc/GMT-14"):
            with self.subTest(zone=zone):
                with tempfile.TemporaryDirectory() as out_dir:
                    utc = datetime.timezone.utc
                    before = datetime.datetime.now(utc).date().isoformat()
                    subprocess.run(
                        [sys.executable, script, SAMPLE, "--out", out_dir],
                        env=dict(os.environ, TZ=zone), check=True,
                        stdout=subprocess.DEVNULL)
                    after = datetime.datetime.now(utc).date().isoformat()
                    self.assertIn(sorted(os.listdir(out_dir))[0], (
                        "evidence-%s.json" % before,
                        "evidence-%s.json" % after))

    def test_duplicate_event_id_is_refused(self):
        events = sample_events()
        events.append(dict(events[0]))
        with self.assertRaises(ValueError):
            evidence_export.build_report(events, "2026-01-07")

    def test_empty_input_gives_an_empty_report(self):
        report = evidence_export.build_report([], "2026-01-07")
        self.assertEqual(report["event_count"], 0)
        self.assertEqual(report["period"],
                         {"first_event": None, "last_event": None})
        self.assertTrue(evidence_export.verify(report))

    def test_command_writes_dated_json_and_markdown(self):
        with tempfile.TemporaryDirectory() as out_dir:
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = evidence_export.main(
                    [SAMPLE, "--out", out_dir, "--date", "2026-01-07"])
            self.assertEqual(status, 0)
            self.assertEqual(sorted(os.listdir(out_dir)), [
                "evidence-2026-01-07.json", "evidence-2026-01-07.md"])
            json_path = os.path.join(out_dir, "evidence-2026-01-07.json")
            with open(json_path, encoding="utf-8") as handle:
                written = json.load(handle)
            self.assertTrue(evidence_export.verify(written))
            md_path = os.path.join(out_dir, "evidence-2026-01-07.md")
            with open(md_path, encoding="utf-8") as handle:
                markdown = handle.read()
            self.assertIn("# Evidence export 2026-01-07", markdown)
            self.assertIn(written["content_hash"], markdown)
            self.assertIn("| refund.approve | 2 |", markdown)
            self.assertIn(written["content_hash"], output.getvalue())
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    evidence_export.main(["--verify", json_path]), 0)
                written["events"][0]["actor"] = "user-9999"
                with open(json_path, "w", encoding="utf-8") as handle:
                    json.dump(written, handle)
                self.assertEqual(
                    evidence_export.main(["--verify", json_path]), 1)

    def test_verify_fails_after_an_edit_to_the_summary(self):
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        self.assertTrue(evidence_export.verify(report))
        edits = {
            "counts_by_outcome": {"allowed": 4},
            "counts_by_action": {"refund.approve": 4},
            "period": {"first_event": "x",
                       "last_event": report["period"]["last_event"]},
            "event_count": 5,
            "report_date": "07/01/2026",
            "note": "reviewed",
        }
        for field, value in edits.items():
            with self.subTest(field=field):
                edited = copy.deepcopy(report)
                edited[field] = value
                self.assertFalse(evidence_export.verify(edited))
        with self.subTest(field="report_date, another valid date"):
            edited = copy.deepcopy(report)
            edited["report_date"] = "2026-01-08"
            self.assertTrue(evidence_export.verify(edited))
        with tempfile.TemporaryDirectory() as out_dir:
            edited = copy.deepcopy(report)
            edited["counts_by_outcome"] = {"allowed": 4}
            path = os.path.join(out_dir, "report.json")
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(edited, handle)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                status = evidence_export.main(["--verify", path])
            self.assertEqual(status, 1)
            self.assertEqual(output.getvalue(), "report does not match\n")

    def test_verify_tells_a_count_from_a_value_that_equals_it(self):
        # In Python 4 == 4.0 and 1 == True, so a plain compare lets these
        # edits through.
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        self.assertEqual(report["counts_by_action"]["role.grant"], 1)
        edited = copy.deepcopy(report)
        edited["event_count"] = 4.0
        self.assertFalse(evidence_export.verify(edited))
        edited = copy.deepcopy(report)
        edited["counts_by_action"]["role.grant"] = True
        self.assertFalse(evidence_export.verify(edited))

    def test_input_that_is_nested_too_deep_is_refused(self):
        with tempfile.TemporaryDirectory() as out_dir:
            path = os.path.join(out_dir, "events.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("[" * 200000)
            with contextlib.redirect_stderr(io.StringIO()):
                status = evidence_export.main([path, "--out", out_dir])
            self.assertEqual(status, 2)
            self.assertEqual(os.listdir(out_dir), ["events.json"])

    def test_verify_of_a_file_that_is_not_a_report_fails(self):
        for content in (b"[]", b'"x"', b"not json", b"\xff\xfe",
                        b"[" * 200000):
            with self.subTest(content=content):
                with tempfile.TemporaryDirectory() as out_dir:
                    path = os.path.join(out_dir, "report.json")
                    with open(path, "wb") as handle:
                        handle.write(content)
                    output = io.StringIO()
                    with contextlib.redirect_stdout(output):
                        status = evidence_export.main(["--verify", path])
                    self.assertEqual(status, 1)
                    self.assertEqual(output.getvalue(),
                                     "report does not match\n")

    def test_bad_date_is_refused(self):
        with tempfile.TemporaryDirectory() as out_dir:
            with contextlib.redirect_stderr(io.StringIO()):
                status = evidence_export.main(
                    [SAMPLE, "--out", out_dir, "--date", "07/01/2026"])
            self.assertEqual(status, 2)
            self.assertEqual(os.listdir(out_dir), [])


if __name__ == "__main__":
    unittest.main()
