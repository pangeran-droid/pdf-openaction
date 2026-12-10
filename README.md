# PDF OpenAction

A command-line utility to inspect PDF document actions, inventory reachable
action dictionaries, and set a JavaScript `/OpenAction` for controlled testing.

## Requirements

- Python 3.10 or later
- pikepdf (installed automatically)

## Install

Clone repository
```bash
git clone https://github.com/pangeran-droid/pdf-openaction
cd pdf-openaction
```

```bash
python -m pip install .
```

## Usage

```bash
ubuntu@ubuntu:~$ pdf-openaction -h
                ______                                  __  _
     ____  ____/ / __/___  ____  ___  ____  ____ ______/ /_(_)___  ____
    / __ \/ __  / /_/ __ \/ __ \/ _ \/ __ \/ __ `/ ___/ __/ / __ \/ __ \
   / /_/ / /_/ / __/ /_/ / /_/ /  __/ / / / /_/ / /__/ /_/ / /_/ / / / /
  / .___/\__,_/_/  \____/ .___/\___/_/ /_/\__,_/\___/\__/_/\____/_/ /_/
 /_/                   /_/
usage: pdf-openaction [-h] {set,inspect,scan} ...

Inspect, scan, and set PDF document actions.

positional arguments:
  {set,inspect,scan}
    set               Add or replace the PDF /OpenAction JavaScript
    inspect           Inspect the document catalog /OpenAction
    scan              List action dictionaries reachable from the PDF catalog as JSON

options:
  -h, --help          show this help message and exit

Examples:
  pdf-openaction scan sample.pdf
  pdf-openaction inspect sample.pdf
  pdf-openaction set sample.pdf --js 'app.alert("test");' --output modified.pdf

Use '<command> --help' for command-specific details.
```

Scan a PDF and print JSON findings:

```bash
pdf-openaction scan sample.pdf
```

Each finding includes a catalog-relative `location`, an indirect `object_id`
when available, the action `subtype`, a `review_flags` list, and a short
JavaScript preview when present. Review flags identify action types that merit
manual review; they are not vulnerability verdicts. The scanner follows
dictionaries, arrays, and `/Next` chains, and expands each indirect object once
to avoid cycles.

Inspect the catalog `/OpenAction` or set one in an output copy:

```bash
pdf-openaction inspect sample.pdf
pdf-openaction set sample.pdf --js 'app.alert("test");' --output test-output.pdf
```

`scan` and `inspect` are read-only. `set` writes a new PDF by default, named
`modified_<input-name>` beside the source; use `--output` to choose another
path. Avoid overwriting your original during testing.

## Development

Run the test suite with:

```bash
python -m unittest discover -s tests -v
```

## Example

`default command`
<img src=".github/assets/example.png" />

`example target`
<img src=".github/assets/example2.png" />

`preview file`
<img src=".github/assets/example3.png" />

## Scope and Safety

This tool inventories action dictionaries reachable from the PDF catalog. It
does not execute JavaScript, prove that a document is vulnerable, or certify
that a document is safe. Treat untrusted PDFs as potentially hostile and
analyze them in an isolated environment.