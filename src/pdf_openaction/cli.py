import argparse
import json
import os
from pathlib import Path
import sys
from typing import TypedDict

import pikepdf


BANNER = r"""                ______                                  __  _
     ____  ____/ / __/___  ____  ___  ____  ____ ______/ /_(_)___  ____
    / __ \/ __  / /_/ __ \/ __ \/ _ \/ __ \/ __ `/ ___/ __/ / __ \/ __ \
   / /_/ / /_/ / __/ /_/ / /_/ /  __/ / / / /_/ / /__/ /_/ / /_/ / / / /
  / .___/\__,_/_/  \____/ .___/\___/_/ /_/\__,_/\___/\__/_/\____/_/ /_/
 /_/                   /_/"""


def _supports_color() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


class BannerArgumentParser(argparse.ArgumentParser):
    def format_help(self) -> str:
        banner = f"\033[96m{BANNER}\033[0m" if _supports_color() else BANNER
        return f"{banner}\n{super().format_help()}"


ACTION_SUBTYPES = {
    "/GoTo",
    "/GoToR",
    "/GoToE",
    "/Launch",
    "/Thread",
    "/URI",
    "/Sound",
    "/Movie",
    "/Hide",
    "/Named",
    "/SubmitForm",
    "/ResetForm",
    "/ImportData",
    "/JavaScript",
    "/SetOCGState",
    "/Rendition",
    "/Trans",
    "/GoTo3DView",
}

REVIEW_FLAGS = {
    "/JavaScript": "javascript",
    "/Launch": "launch",
    "/URI": "external_uri",
    "/SubmitForm": "form_submission",
    "/ImportData": "data_import",
}


class ActionFinding(TypedDict):
    location: str
    object_id: str | None
    subtype: str | None
    has_javascript: bool
    review_flags: list[str]
    javascript_preview: str | None


def _javascript_preview(value: pikepdf.Object, limit: int = 120) -> str:
    if isinstance(value, pikepdf.Stream):
        text = value.read_bytes().decode("utf-8", errors="replace")
    else:
        text = str(value)
    return text[:limit]


def _object_id(obj: pikepdf.Object) -> str | None:
    if not obj.is_indirect:
        return None
    object_number, generation = obj.objgen
    return f"{object_number} {generation} R"


def scan_pdf_actions(pdf_path: str | Path) -> list[ActionFinding]:
    """Return action dictionaries reachable from the PDF catalog."""
    src = Path(pdf_path)
    if not src.exists():
        raise FileNotFoundError(f"File not found: {src}")

    findings: list[ActionFinding] = []
    visited_indirect: set[tuple[int, int]] = set()
    pending: list[tuple[str, pikepdf.Object]] = []

    try:
        with pikepdf.open(src) as pdf:
            pending.append(("$", pdf.Root))
            while pending:
                location, obj = pending.pop()
                if isinstance(obj, pikepdf.Dictionary):
                    if obj.is_indirect:
                        if obj.objgen in visited_indirect:
                            continue
                        visited_indirect.add(obj.objgen)

                    subtype_value = obj.get("/S")
                    subtype = str(subtype_value) if subtype_value is not None else None
                    is_action = (
                        str(obj.get("/Type")) == "/Action"
                        or subtype in ACTION_SUBTYPES
                    )
                    if is_action:
                        js_value = obj.get("/JS")
                        findings.append({
                            "location": location,
                            "object_id": _object_id(obj),
                            "subtype": subtype,
                            "has_javascript": js_value is not None,
                            "review_flags": (
                                [REVIEW_FLAGS[subtype]]
                                if subtype in REVIEW_FLAGS
                                else []
                            ),
                            "javascript_preview": (
                                _javascript_preview(js_value) if js_value is not None else None
                            ),
                        })

                    for key in reversed(list(obj.keys())):
                        pending.append((f"{location}{key}", obj[key]))
                elif isinstance(obj, pikepdf.Array):
                    if obj.is_indirect:
                        if obj.objgen in visited_indirect:
                            continue
                        visited_indirect.add(obj.objgen)
                    for index in range(len(obj) - 1, -1, -1):
                        pending.append((f"{location}[{index}]", obj[index]))
    except pikepdf.PdfError as exc:
        raise RuntimeError(f"Failed to scan PDF: {exc}") from exc

    return findings


def set_open_action_js(
    input_path: str | Path,
    js_code: str,
    output_path: str | Path | None = None,
) -> Path:
    src = Path(input_path)
    if not src.exists():
        raise FileNotFoundError(f"File not found: {src}")

    dst = Path(output_path) if output_path else src.with_name(f"modified_{src.name}")

    try:
        with pikepdf.open(src) as pdf:
            js_action = pikepdf.Dictionary({
                "/Type": pikepdf.Name("/Action"),
                "/S": pikepdf.Name("/JavaScript"),
                "/JS": pikepdf.String(js_code),
            })
            pdf.Root["/OpenAction"] = js_action
            pdf.save(dst)
    except pikepdf.PdfError as exc:
        raise RuntimeError(f"Failed to process PDF: {exc}") from exc

    return dst


def inspect_open_action(pdf_path: str | Path) -> dict[str, str | None]:
    src = Path(pdf_path)
    if not src.exists():
        raise FileNotFoundError(f"File not found: {src}")

    try:
        with pikepdf.open(src) as pdf:
            open_action = pdf.Root.get("/OpenAction")
            if open_action is None:
                return {"has_open_action": "false", "subtype": None, "js_preview": None}
            if not isinstance(open_action, pikepdf.Dictionary):
                return {"has_open_action": "true", "subtype": None, "js_preview": None}

            subtype = str(open_action.get("/S")) if "/S" in open_action else None
            js_val = open_action.get("/JS")
            return {
                "has_open_action": "true",
                "subtype": subtype,
                "js_preview": _javascript_preview(js_val) if js_val is not None else None,
            }
    except pikepdf.PdfError as exc:
        raise RuntimeError(f"Failed to inspect PDF: {exc}") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = BannerArgumentParser(
        prog="pdf-openaction",
        description="Inspect, scan, and set PDF document actions.",
        epilog=(
            "Examples:\n"
            "  pdf-openaction scan sample.pdf\n"
            "  pdf-openaction inspect sample.pdf\n"
            "  pdf-openaction set sample.pdf --js 'app.alert(\"test\");' "
            "--output modified.pdf\n\n"
            "Use '<command> --help' for command-specific details."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        parser_class=BannerArgumentParser,
    )

    set_cmd = subparsers.add_parser(
        "set",
        help="Add or replace the PDF /OpenAction JavaScript",
        description="Add or replace the catalog /OpenAction JavaScript.",
        epilog=(
            "Writes a modified PDF to a separate output path. By default, the "
            "output is written beside the source as 'modified_<input-name>'."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    set_cmd.add_argument("input_pdf", help="Source PDF path")
    set_cmd.add_argument("-o", "--output", help="Output PDF path")
    set_cmd.add_argument(
        "-j",
        "--js",
        default='app.alert("PDF OpenAction JS test");',
        help="JavaScript snippet for /OpenAction",
    )

    inspect_cmd = subparsers.add_parser(
        "inspect",
        help="Inspect the document catalog /OpenAction",
        description="Inspect the document catalog /OpenAction without modifying the PDF.",
        epilog="Results are printed as JSON. A destination-style /OpenAction has no action subtype.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    inspect_cmd.add_argument("input_pdf", help="PDF path to inspect")

    scan_cmd = subparsers.add_parser(
        "scan",
        help="List action dictionaries reachable from the PDF catalog as JSON",
        description="Inventory reachable PDF action dictionaries without modifying the file.",
        epilog=(
            "Each JSON finding includes its location, object reference when available, "
            "action subtype, review flags, and a JavaScript preview when present. "
            "Review flags are triage hints, not vulnerability verdicts."
        ),
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    scan_cmd.add_argument("input_pdf", help="PDF path to scan")

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    try:
        if args.command == "set":
            out = set_open_action_js(args.input_pdf, args.js, args.output)
            print(f"Saved: {out}")
        elif args.command == "inspect":
            info = inspect_open_action(args.input_pdf)
            print(json.dumps(info, indent=2, ensure_ascii=False))
        elif args.command == "scan":
            print(json.dumps(scan_pdf_actions(args.input_pdf), indent=2, ensure_ascii=False))
    except (OSError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
