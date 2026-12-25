# Compliance report scaffold

An evidence export in Python 3, standard library only: audit events in, a dated JSON and Markdown report with a content hash out.

## What it is for

This is an engineering scaffold for collecting evidence. A reviewer or an auditor asks "show me who approved refunds in that period"; the script turns a list of audit events into a report a person can read and a machine can check.

It is not legal or compliance advice. It does not say what a regulation requires, which events you must keep, or whether a control passed. Legal interpretation and sign-off stay with the operator's compliance function.

`evidence_export.py` reads a JSON list of events. Each event has six text fields: `id`, `timestamp`, `actor`, `action`, `resource`, `outcome`. An event may carry more fields; the report copies them and the hash covers them. An event with a missing, empty or non-text field, or an id that appears twice, stops the export. So does an object that names one key twice, a number that JSON cannot hold (`NaN`, `Infinity`, `1e999`), an events file that cannot be opened, an `--out` folder that cannot be created, and a `--date` that is not a date written as `YYYY-MM-DD` (an empty `--date ""` included). In each case the export prints the reason, exits 2 and writes no report file. The script writes:

- `evidence-<date>.json`: the report date, the event count, the first and last event time, counts by action and by outcome, the events ordered by timestamp and id, and `content_hash`.
- `evidence-<date>.md`: the same summary as a list and two tables, and one row per event with its six fields. Extra fields are in the JSON file only.

`content_hash` is the SHA-256 of the ordered events as canonical JSON (sorted keys, no extra spaces, UTF-8). The same events give the same hash in any input order and on any report date. A changed, added or removed event gives another hash.

## Run it

From this folder, with the synthetic events in [`sample_events.json`](sample_events.json):

```bash
python3 evidence_export.py sample_events.json --out out --date 2026-01-07
python3 evidence_export.py --verify out/evidence-2026-01-07.json
```

The first command prints the two file paths and the hash. The second builds the report again from the events in the file and compares the two. It prints `report matches` and exits 0; after an edit to the events, the hash, the event count, the period or a count table in the file it prints `report does not match` and exits 1, as it does for a file that is not a report or that names one key twice. The compare is on the JSON text, so a count rewritten as `4.0` or `true` does not match either. It accepts any report date that is a valid date written as `YYYY-MM-DD`, and it does not read the Markdown file. Without `--date` the report takes today's date in UTC.

## Run the test

From this folder:

```bash
python3 -m unittest -v
```

It runs 32 tests. No network, no account, nothing to install.

## What it does not cover

- Where the events come from. Export them from your own audit log, and map your field names to the six fields.
- The Markdown file. `--verify` reads the JSON file only, so an edit to `evidence-<date>.md` is not detected. Write it again from a verified JSON file when in doubt.
- Proof of origin. The hash shows that the events in a report match the hash in the same report. A person who can rewrite the whole file can also rewrite the hash. To detect that, store the hash where the writer of the report cannot change it, or sign it.
- Completeness. The script cannot know about an event that was never recorded.
- Timestamps. They are compared as text, so use one format in one time zone, for example ISO 8601 in UTC as in the sample.
- Redaction, retention and access rules for the report itself. The report copies each event as it is.
- Deep nesting. How deep an extra field may nest depends on the Python that runs the script. Past that limit the export exits 2 and writes no file, and `--verify` prints `report does not match`. Below it, the indented JSON report grows with the square of the depth: one extra field 2000 lists deep gave a report of 8 MB here. When the memory for that text runs out, the export also exits 2 and writes no file.
- A full disk or a lost folder in the middle of a write. Both texts are built before the first file is opened, but the two files are written one after the other.
- A report file that is missing or cannot be opened. `--verify` then ends with Python's own error.

`__init__.py` is empty. It is there so that `python3 -m unittest discover -s templates -p 'test_*.py'` from the repository root finds this folder's test.
