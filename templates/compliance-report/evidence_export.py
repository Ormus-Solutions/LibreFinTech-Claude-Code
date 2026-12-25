"""Evidence export scaffold: audit events in, a dated report with a hash out.

Python 3 standard library only. It reads a JSON list of audit events and
writes two files: `evidence-<date>.json` (for machines) and
`evidence-<date>.md` (for a reviewer). Both carry a SHA-256 content hash of
the events, so a reader can tell whether the events in a report were changed
after the export. `--verify` checks the JSON file: its events against its
hash and its summary. It does not read the Markdown file.

This collects evidence. It does not decide what a regulation requires, and
it does not judge whether a control passed. That stays with the operator's
compliance function.

Usage:
    python3 evidence_export.py EVENTS.json --out DIR [--date YYYY-MM-DD]
    python3 evidence_export.py --verify REPORT.json
"""

import argparse
import datetime
import hashlib
import json
import os
import sys

REQUIRED_FIELDS = ("id", "timestamp", "actor", "action", "resource", "outcome")


def _no_repeated_key(pairs):
    members = {}
    for key, value in pairs:
        if key in members:
            raise ValueError("the key %r appears twice in one object" % key)
        members[key] = value
    return members


def load_json(handle):
    """Read JSON and refuse an object that names one key twice.

    Plain `json.load` keeps the last of two equal keys without a word, so
    a file could show one value to a reader and another to this script.
    """
    return json.load(handle, object_pairs_hook=_no_repeated_key)


def check_date(text):
    """Refuse a report date that is not written as YYYY-MM-DD.

    Python 3.11 and later also read 20260107 and 2026-W02-3 as dates.
    """
    if datetime.date.fromisoformat(text).isoformat() != text:
        raise ValueError("the date %r is not written as YYYY-MM-DD" % text)


def normalize(events):
    """Check the events and return them in a stable order."""
    if not isinstance(events, list):
        raise ValueError("the input must be a JSON list of events")
    seen = set()
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError("event %d is not an object" % index)
        for field in REQUIRED_FIELDS:
            if not isinstance(event.get(field), str) or not event[field]:
                raise ValueError(
                    "event %d has no text field %r" % (index, field))
        if event["id"] in seen:
            raise ValueError("event id %r appears twice" % event["id"])
        seen.add(event["id"])
    return sorted(events, key=lambda event: (event["timestamp"], event["id"]))


def content_hash(events):
    """SHA-256 over the canonical JSON of the ordered events.

    Canonical means sorted keys, no extra spaces, UTF-8. The same events give
    the same hash in any input order and on any export date. A number that
    JSON cannot hold (NaN, Infinity) raises ValueError.
    """
    canonical = json.dumps(events, sort_keys=True, separators=(",", ":"),
                           ensure_ascii=False, allow_nan=False)
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def count_by(events, field):
    counts = {}
    for event in events:
        counts[event[field]] = counts.get(event[field], 0) + 1
    return dict(sorted(counts.items()))


def build_report(events, report_date):
    events = normalize(events)
    return {
        "report_date": report_date,
        "event_count": len(events),
        "period": {
            "first_event": events[0]["timestamp"] if events else None,
            "last_event": events[-1]["timestamp"] if events else None,
        },
        "counts_by_action": count_by(events, "action"),
        "counts_by_outcome": count_by(events, "outcome"),
        "content_hash": content_hash(events),
        "events": events,
    }


def cell(text):
    """Keep one event field inside one Markdown table cell."""
    text = text.replace("\\", "\\\\").replace("|", "\\|")
    return text.replace("\r", " ").replace("\n", " ")


def render_markdown(report):
    lines = [
        "# Evidence export " + report["report_date"],
        "",
        "- Events: %d" % report["event_count"],
        "- First event: %s" % (report["period"]["first_event"] or "none"),
        "- Last event: %s" % (report["period"]["last_event"] or "none"),
        "- Content hash: `%s`" % report["content_hash"],
        "",
        "This file lists recorded events. It is evidence for a reviewer, not",
        "a statement that a control passed or that a rule is met.",
        "",
        "## Events by action",
        "",
        "| Action | Count |",
        "|---|---|",
    ]
    for action, count in report["counts_by_action"].items():
        lines.append("| %s | %d |" % (cell(action), count))
    lines += ["", "## Events by outcome", "", "| Outcome | Count |", "|---|---|"]
    for outcome, count in report["counts_by_outcome"].items():
        lines.append("| %s | %d |" % (cell(outcome), count))
    lines += [
        "",
        "## Events",
        "",
        "| Timestamp | Id | Actor | Action | Resource | Outcome |",
        "|---|---|---|---|---|---|",
    ]
    for event in report["events"]:
        lines.append("| " + " | ".join(
            cell(event[field]) for field in
            ("timestamp", "id", "actor", "action", "resource", "outcome"))
            + " |")
    return "\n".join(lines) + "\n"


def write_report(report, out_dir):
    """Write the JSON and Markdown files. Returns their two paths.

    Both texts are built before a file is opened, so a report that cannot
    be turned into text (events nested too deep, for one) leaves no file.
    The indented text grows with the square of the nesting depth.
    """
    text = json.dumps(report, indent=2, sort_keys=True, ensure_ascii=False)
    markdown = render_markdown(report)
    os.makedirs(out_dir, exist_ok=True)
    base = os.path.join(out_dir, "evidence-" + report["report_date"])
    with open(base + ".json", "w", encoding="utf-8") as handle:
        handle.write(text + "\n")
    with open(base + ".md", "w", encoding="utf-8") as handle:
        handle.write(markdown)
    return base + ".json", base + ".md"


def verify(report):
    """True when the report is exactly what its own events give.

    The report is built again from its events and its date, and the two are
    compared: the hash, the count, the period, both count tables and the
    order of the events. A field that the export does not write fails too.
    The two are compared as JSON text, so a count written as 4.0 or as true
    fails although Python calls it equal to 4 or to 1.
    """
    if not isinstance(report, dict):
        return False
    try:
        check_date(report.get("report_date"))
        rebuilt = build_report(report.get("events"), report["report_date"])
        return (json.dumps(report, sort_keys=True)
                == json.dumps(rebuilt, sort_keys=True))
    except (TypeError, ValueError, RecursionError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("events", nargs="?", help="JSON file: a list of events")
    parser.add_argument("--out", help="folder for the two report files")
    parser.add_argument("--date", help="report date, YYYY-MM-DD (default: today, UTC)")
    parser.add_argument("--verify", metavar="REPORT", help="check a JSON report")
    args = parser.parse_args(argv)

    if args.verify:
        try:
            with open(args.verify, encoding="utf-8") as handle:
                ok = verify(load_json(handle))
        # Not JSON, not UTF-8, a key named twice, nested too deep.
        except (ValueError, RecursionError):
            ok = False
        print("report matches" if ok else "report does not match")
        return 0 if ok else 1
    if not args.events or not args.out:
        parser.error("give EVENTS.json and --out DIR, or --verify REPORT.json")
    report_date = args.date
    if report_date is None:  # an empty --date is refused, not replaced
        report_date = datetime.datetime.now(
            datetime.timezone.utc).date().isoformat()
    try:
        check_date(report_date)
        with open(args.events, encoding="utf-8") as handle:
            report = build_report(load_json(handle), report_date)
        paths = write_report(report, args.out)
    # MemoryError: the indented text of a deep event did not fit.
    except (OSError, ValueError, RecursionError, MemoryError) as error:
        print("evidence_export: %s" % (str(error) or type(error).__name__),
              file=sys.stderr)
        return 2
    for path in paths:
        print(path)
    print(report["content_hash"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
