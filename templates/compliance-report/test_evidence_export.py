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
            "content_hash": "sha256:" + "0" * 64,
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

    def export(self, out_dir, text):
        """Run the export on `text` as the events file. Returns
        (status, stdout, stderr, the files it left in the folder)."""
        path = os.path.join(out_dir, "events.json")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(errors):
            status = evidence_export.main(
                [path, "--out", out_dir, "--date", "2026-01-07"])
        left = sorted(set(os.listdir(out_dir)) - {"events.json"})
        return status, output.getvalue(), errors.getvalue(), left

    def check(self, path):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = evidence_export.main(["--verify", path])
        return status, output.getvalue()

    def test_deep_extra_field_leaves_a_whole_report_or_none(self):
        # Deep enough to pass the parser and the hash and to stop the
        # indented writer on the Python that ran this first. Either way: a
        # report that verifies, or exit 2 and no file. No deeper than 2000:
        # the indented report grows with the square of the depth.
        for depth in (990, 2000):
            for opening, closing in ("[]", ('{"a":', "}")):
                with self.subTest(depth=depth, opening=opening):
                    events = sample_events()
                    text = json.dumps(events)[:-2] + ', "extra": %s1%s}]' % (
                        opening * depth, closing * depth)
                    with tempfile.TemporaryDirectory() as out_dir:
                        status, _, errors, left = self.export(out_dir, text)
                        self.assertNotIn("Traceback", errors)
                        if status == 0:
                            self.assertEqual(left, [
                                "evidence-2026-01-07.json",
                                "evidence-2026-01-07.md"])
                            self.assertEqual(
                                self.check(os.path.join(out_dir, left[0])),
                                (0, "report matches\n"))
                        else:
                            self.assertEqual(status, 2)
                            self.assertEqual(left, [])

    def test_report_text_grows_with_the_square_of_the_depth(self):
        def size(depth):
            events = sample_events()
            events[0]["extra"] = json.loads("[" * depth + "1" + "]" * depth)
            report = evidence_export.build_report(events, "2026-01-07")
            return len(json.dumps(report, indent=2, sort_keys=True))

        try:
            small, large = size(200), size(400)
        except RecursionError:
            self.skipTest("this Python stops before a depth of 400")
        self.assertGreater(large, 3 * small)

    def test_export_that_runs_out_of_memory_leaves_no_file(self):
        # The report text is built before a file is opened, so memory that
        # runs out there (a deep extra field, for one) leaves nothing.
        real = json.dumps

        def dumps(value, **options):
            if "indent" in options:
                raise MemoryError()
            return real(value, **options)

        evidence_export.json.dumps = dumps
        self.addCleanup(setattr, evidence_export.json, "dumps", real)
        with tempfile.TemporaryDirectory() as out_dir:
            status, output, errors, left = self.export(
                out_dir, json.dumps(sample_events()))
        self.assertEqual(status, 2)
        self.assertEqual(output, "")
        self.assertEqual(errors, "evidence_export: MemoryError\n")
        self.assertEqual(left, [])

    def test_key_named_twice_is_refused(self):
        # json.load keeps the last of two equal keys, so without the check
        # a file shows one value to a reader and another to the script.
        events = json.dumps(sample_events())
        once = '"outcome": "denied"'
        self.assertEqual(events.count(once), 1)
        twice = events.replace(once, once + ', "outcome": "allowed"')
        nested = events[:-2] + ', "extra": {"a": 1, "a": 2}}]'
        for text in (twice, nested):
            with self.subTest(text=text[-60:]):
                with tempfile.TemporaryDirectory() as out_dir:
                    status, _, errors, left = self.export(out_dir, text)
                    self.assertEqual(status, 2)
                    self.assertIn("appears twice", errors)
                    self.assertEqual(left, [])
        with tempfile.TemporaryDirectory() as out_dir:
            status, _, _, left = self.export(out_dir, events)
            self.assertEqual(status, 0)
            path = os.path.join(out_dir, left[0])
            self.assertEqual(self.check(path), (0, "report matches\n"))
            with open(path, encoding="utf-8") as handle:
                report = handle.read()
            real = '"event_count": 4'
            self.assertEqual(report.count(real), 1)
            for edited in (
                    report.replace(real, '"event_count": 999,\n  ' + real),
                    report.replace(once, '"outcome": "allowed", ' + once)):
                self.assertNotEqual(edited, report)
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(edited)
                self.assertEqual(
                    self.check(path), (1, "report does not match\n"))

    def test_number_that_json_cannot_hold_is_refused(self):
        events = json.dumps(sample_events())
        for number in ("NaN", "Infinity", "-Infinity", "1e999"):
            with self.subTest(number=number):
                text = events[:-2] + ', "extra": [%s]}]' % number
                with tempfile.TemporaryDirectory() as out_dir:
                    status, _, errors, left = self.export(out_dir, text)
                    self.assertEqual(status, 2)
                    self.assertNotIn("Traceback", errors)
                    self.assertEqual(left, [])
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        report["events"][0]["extra"] = float("nan")
        self.assertFalse(evidence_export.verify(report))

    def test_event_that_fails_a_check_stops_the_command(self):
        events = sample_events()
        missing = [dict(event) for event in events]
        del missing[0]["actor"]
        for bad in (missing, events + [dict(events[0])], {"events": events}):
            with self.subTest(bad=str(bad)[:40]):
                with tempfile.TemporaryDirectory() as out_dir:
                    status, output, errors, left = self.export(
                        out_dir, json.dumps(bad))
                    self.assertEqual(status, 2)
                    self.assertEqual(output, "")
                    self.assertTrue(errors.startswith("evidence_export: "))
                    self.assertEqual(left, [])

    def test_file_that_cannot_be_read_or_written_is_refused(self):
        with tempfile.TemporaryDirectory() as out_dir:
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                status = evidence_export.main(
                    [os.path.join(out_dir, "none.json"), "--out", out_dir])
            self.assertEqual(status, 2)
            self.assertTrue(errors.getvalue().startswith("evidence_export: "))
            self.assertEqual(os.listdir(out_dir), [])
            taken = os.path.join(out_dir, "taken")
            with open(taken, "w", encoding="utf-8"):
                pass
            with contextlib.redirect_stderr(io.StringIO()):
                status = evidence_export.main([SAMPLE, "--out", taken])
            self.assertEqual(status, 2)
            self.assertEqual(os.listdir(out_dir), ["taken"])

    def test_command_prints_the_two_paths_and_the_hash(self):
        with tempfile.TemporaryDirectory() as out_dir:
            with open(SAMPLE, encoding="utf-8") as handle:
                status, output, _, left = self.export(out_dir, handle.read())
            self.assertEqual(status, 0)
            self.assertEqual(output.splitlines(), [
                os.path.join(out_dir, "evidence-2026-01-07.json"),
                os.path.join(out_dir, "evidence-2026-01-07.md"),
                "sha256:52c2ecb6f480c5a7249b46bc6bd2998de1d23aa65f72797243"
                "bcab9ab9f68e42"])

    def test_verify_does_not_read_the_markdown_file(self):
        with tempfile.TemporaryDirectory() as out_dir:
            with open(SAMPLE, encoding="utf-8") as handle:
                _, _, _, left = self.export(out_dir, handle.read())
            json_path, md_path = (os.path.join(out_dir, name) for name in left)
            with open(md_path, "w", encoding="utf-8") as handle:
                handle.write("# Evidence export 2026-01-07\n\n- Events: 0\n")
            self.assertEqual(self.check(json_path), (0, "report matches\n"))
            os.remove(md_path)
            self.assertEqual(self.check(json_path), (0, "report matches\n"))

    def test_extra_field_is_copied_and_hashed(self):
        events = sample_events()
        plain = evidence_export.build_report(events, "2026-01-07")
        events[0]["ticket"] = {"id": 7, "tags": ["refund", None, 1.5]}
        report = evidence_export.build_report(events, "2026-01-07")
        copied = [event for event in report["events"]
                  if event["id"] == events[0]["id"]]
        self.assertEqual(copied, [events[0]])
        self.assertNotEqual(report["content_hash"], plain["content_hash"])
        self.assertTrue(evidence_export.verify(report))
        # The Markdown file shows the six fields only.
        self.assertNotIn("ticket", evidence_export.render_markdown(report))
        report["events"][report["events"].index(events[0])]["ticket"] = {}
        self.assertFalse(evidence_export.verify(report))

    def test_markdown_row_survives_a_carriage_return(self):
        events = sample_events()
        events[0]["resource"] = "refund/a\rb\r\nc"
        report = evidence_export.build_report(events, "2026-01-07")
        markdown = evidence_export.render_markdown(report)
        self.assertNotIn("\r", markdown)
        lines = markdown.split("\n")
        rows = lines[lines.index("## Events") + 4:-1]
        self.assertEqual(len(rows), len(events))
        self.assertIn("| refund/a b  c |", "\n".join(rows))

    def test_bad_date_is_refused(self):
        with tempfile.TemporaryDirectory() as out_dir:
            with contextlib.redirect_stderr(io.StringIO()):
                status = evidence_export.main(
                    [SAMPLE, "--out", out_dir, "--date", "07/01/2026"])
            self.assertEqual(status, 2)
            self.assertEqual(os.listdir(out_dir), [])

    def test_empty_date_is_refused(self):
        # A script that passes an empty variable must not get today's report.
        with tempfile.TemporaryDirectory() as folder:
            out_dir = os.path.join(folder, "out")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                status = evidence_export.main(
                    [SAMPLE, "--out", out_dir, "--date", ""])
            self.assertEqual(status, 2)
            self.assertIn("evidence_export:", errors.getvalue())
            self.assertFalse(os.path.exists(out_dir))

    def test_date_in_another_iso_form_is_refused(self):
        # Python 3.11 and later read these as dates too. The report date is
        # part of the file name, so one written form is accepted.
        report = evidence_export.build_report(sample_events(), "2026-01-07")
        for date in ("20260107", "2026-W02-3"):
            with self.subTest(date=date):
                with tempfile.TemporaryDirectory() as out_dir:
                    errors = io.StringIO()
                    with contextlib.redirect_stderr(errors):
                        status = evidence_export.main(
                            [SAMPLE, "--out", out_dir, "--date", date])
                    self.assertEqual(status, 2)
                    self.assertNotIn("Traceback", errors.getvalue())
                    self.assertEqual(os.listdir(out_dir), [])
                self.assertFalse(evidence_export.verify(
                    dict(report, report_date=date)))


if __name__ == "__main__":
    unittest.main()
