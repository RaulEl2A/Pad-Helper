"""Standalone Pad Helper workbook extractor.

Run without arguments for the Tkinter interface, or provide --tmt and --output
for a local command-line extraction.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from logic.extraction_service import ExtractionFailure, PadExtractionService
from logic.pad_data_json import load_pad_data_file, save_pad_data_file


def build_argument_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract Pad Helper data from local Excel workbooks."
    )
    parser.add_argument("--tmt", type=Path, help="TMT workbook path")
    parser.add_argument(
        "--ts",
        nargs="*",
        type=Path,
        default=[],
        help="Tech Sheet workbook paths",
    )
    parser.add_argument("--output", type=Path, help="Output JSON file path")
    parser.add_argument(
        "--previous",
        type=Path,
        help="Previous Pad Helper JSON for incremental refresh",
    )
    parser.add_argument(
        "--details",
        action="store_true",
        help="Print technical error details",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_argument_parser()
    args = parser.parse_args(argv)
    if args.tmt is None:
        if args.output or args.ts or args.previous:
            parser.error("--tmt is required for command-line extraction")
        from ui.extractor_window import launch_extractor

        launch_extractor()
        return 0
    if args.output is None:
        parser.error("--output is required when --tmt is provided")

    previous = None
    if args.previous:
        try:
            previous = load_pad_data_file(args.previous)
        except (OSError, ValueError) as exc:
            print(
                f"The previous JSON file {args.previous.name} could not be loaded. "
                "Choose a valid Pad Helper JSON file or omit --previous.",
                file=sys.stderr,
            )
            if args.details:
                print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    try:
        result = PadExtractionService().extract(args.tmt, args.ts, previous)
    except ExtractionFailure as exc:
        for diagnostic in exc.diagnostics:
            print(diagnostic.operator_message(), file=sys.stderr)
            if args.details and diagnostic.technical_details:
                print(diagnostic.technical_details, file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            "An unexpected application error occurred while extracting the workbooks. "
            "The issue may require a software correction.",
            file=sys.stderr,
        )
        if args.details:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    try:
        save_pad_data_file(args.output, result.document)
    except OSError as exc:
        print(
            f"The JSON could not be written to {args.output}. Check the output path and permissions.",
            file=sys.stderr,
        )
        if args.details:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:
        print(
            "An unexpected application error occurred while exporting the JSON. "
            "The issue may require a software correction.",
            file=sys.stderr,
        )
        if args.details:
            print(f"{type(exc).__name__}: {exc}", file=sys.stderr)
        return 3

    summary = result.summary
    print(
        f"Pad: {summary.get('pad_name') or 'Unknown pad'} | "
        f"{summary['well_count']} wells | "
        f"{summary['missing_tech_sheets']} missing Tech Sheets | "
        f"{summary['warning_count']} warnings | "
        f"{summary['data_error_count']} data errors | "
        f"{summary['software_error_count']} software errors"
    )
    for diagnostic in result.diagnostics:
        print(diagnostic.operator_message(), file=sys.stderr)
        if args.details and diagnostic.technical_details:
            print(diagnostic.technical_details, file=sys.stderr)
    print(f"JSON exported: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
