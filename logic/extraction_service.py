"""Tkinter-independent orchestration for local workbook extraction."""

from __future__ import annotations

import hashlib
import json
import re
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from logic.diagnostics import (
    ExtractionDiagnostic,
    diagnostic_from_legacy_warning,
)
from logic.excel_loader import ExcelLoader
from logic.pad_data_json import build_pad_data_document
from logic.parser_ts import TSParser
from logic.parser_ttmt import TTMTParser


@dataclass
class ExtractionResult:
    document: Dict[str, Any]
    diagnostics: List[ExtractionDiagnostic]
    summary: Dict[str, Any]
    changes: Optional[Dict[str, List[str]]] = None


class ExtractionFailure(Exception):
    def __init__(self, diagnostics: List[ExtractionDiagnostic]) -> None:
        self.diagnostics = diagnostics
        super().__init__(diagnostics[0].operator_message() if diagnostics else "Extraction failed.")


class PadExtractionService:
    TMT_SHEETS = [
        "List",
        "ChemDispatch",
        "SetUp",
        "SandBOL",
        "SandInfo",
        "strapCharts",
        "TimeLog",
    ]
    TS_SHEETS = ["Info", "Wellbore", "Chem", "Design", "Database"]

    def __init__(self, loader: Optional[ExcelLoader] = None) -> None:
        self.loader = loader or ExcelLoader()

    def extract(
        self,
        tmt_path: str | Path,
        tech_sheet_paths: Iterable[str | Path] = (),
        previous_document: Optional[Dict[str, Any]] = None,
    ) -> ExtractionResult:
        tmt_path = Path(tmt_path)
        tech_paths = [Path(path) for path in tech_sheet_paths]
        if not tmt_path.is_file():
            raise ExtractionFailure(
                [
                    ExtractionDiagnostic(
                        severity="data_error",
                        message="The selected TMT workbook could not be found.",
                        action="Choose an existing Excel workbook.",
                        can_continue=False,
                        affected_data="no pad data was extracted",
                        file=tmt_path.name,
                    )
                ]
            )

        for path in tech_paths:
            if not path.is_file():
                raise ExtractionFailure(
                    [
                        ExtractionDiagnostic(
                            severity="data_error",
                            message="The selected Tech Sheet workbook could not be found.",
                            action="Choose an existing Excel workbook or remove it from the selection.",
                            can_continue=False,
                            affected_data="the selected Tech Sheet was not extracted",
                            file=path.name,
                        )
                    ]
                )

        diagnostics: List[ExtractionDiagnostic] = []
        try:
            try:
                manifest = self._manifest(tmt_path, tech_paths)
            except OSError as exc:
                raise ExtractionFailure(
                    [self._file_error(tmt_path.name, exc, can_continue=False)]
                ) from exc

            previous_manifest = (previous_document or {}).get("source_manifest", {})
            previous_tmt = previous_manifest.get("tmt", {})
            previous_tech = {
                row.get("file"): row
                for row in previous_manifest.get("tech_sheets", [])
            }
            previous_ttmt_data = None
            previous_ts_data = {}
            if previous_document:
                from logic.pad_data_json import adapt_pad_data_document

                previous_ttmt_data, previous_ts_data = adapt_pad_data_document(
                    previous_document
                )
            if previous_document and previous_tmt.get("sha256") == manifest["tmt"]["sha256"]:
                ttmt_data = previous_ttmt_data
                reused_tmt = True
                diagnostics.extend(self._from_parser(ttmt_data, tmt_path.name, "TMT"))
            else:
                try:
                    self.loader.set_ttmt_file(tmt_path)
                    tmt_sheets = self.loader.read_multiple_sheets(
                        tmt_path,
                        self.TMT_SHEETS,
                    )
                except Exception as exc:
                    raise ExtractionFailure(
                        [
                            self._file_error(
                                tmt_path.name,
                                exc,
                                can_continue=False,
                            )
                        ]
                    ) from exc
                parsed_tmt = TTMTParser(tmt_sheets, str(tmt_path)).parse_all()
                ttmt_data = parsed_tmt
                reused_tmt = False
                diagnostics.extend(self._from_parser(parsed_tmt, tmt_path.name, "TMT"))

            wells = ttmt_data.get("list_tab", {}).get("wells", [])
            ts_data: Dict[str, Any] = {}
            reused_files = []
            changed_files = []
            seen_wells = set()

            for path in tech_paths:
                candidates = matching_wells(path.name, wells)
                if not candidates:
                    diagnostics.append(
                        ExtractionDiagnostic(
                            severity="warning",
                            message="This Tech Sheet filename did not match a TMT well.",
                            action="Rename the file to include one unambiguous TMT well name, then retry.",
                            can_continue=True,
                            affected_data="this Tech Sheet was skipped",
                            file=path.name,
                        )
                    )
                    continue
                if len(candidates) != 1:
                    diagnostics.append(
                        ExtractionDiagnostic(
                            severity="data_error",
                            message=(
                                "The Tech Sheet filename matches more than one TMT well: "
                                + ", ".join(candidates)
                                + "."
                            ),
                            action="Rename the file so it identifies exactly one well.",
                            can_continue=True,
                            affected_data="this Tech Sheet was skipped",
                            file=path.name,
                        )
                    )
                    continue

                well_name = candidates[0]
                if well_name in seen_wells:
                    diagnostics.append(
                        ExtractionDiagnostic(
                            severity="data_error",
                            message=f"More than one Tech Sheet was selected for {well_name}.",
                            action="Keep one authoritative Tech Sheet for this well.",
                            can_continue=True,
                            affected_data="the duplicate Tech Sheet was skipped",
                            file=path.name,
                        )
                    )
                    continue
                seen_wells.add(well_name)

                previous_entry = previous_tech.get(path.name, {})
                if (
                    previous_document
                    and previous_entry.get("sha256") == self._file_hash(path)
                    and well_name in previous_ts_data
                ):
                    ts_data[well_name] = previous_ts_data[well_name]
                    reused_files.append(path.name)
                    reused_data = ts_data[well_name]
                    diagnostics.extend(self._from_parser(
                        {
                            "diagnostics": reused_data.get("diagnostics", []),
                            "warnings": reused_data.get("warnings", reused_data.get("chem_tab", {}).get("warnings", [])),
                        },
                        path.name,
                        well_name,
                    ))
                    continue

                try:
                    self.loader.set_ts_files([path])
                    sheets = self.loader.read_multiple_sheets(path, self.TS_SHEETS)
                except Exception as exc:
                    diagnostics.append(self._file_error(path.name, exc))
                    continue
                try:
                    parsed_ts = TSParser(sheets, str(path)).parse_all()
                except Exception as exc:
                    diagnostics.append(self._software_error(path.name, exc))
                    continue

                combined = dict(parsed_ts.get("wellbore_tab", {}))
                combined["chem_tab"] = parsed_ts.get("chem_tab", {})
                combined["info_tab"] = parsed_ts.get("info_tab", {})
                combined["database_tab"] = parsed_ts.get("database_tab", {})
                combined["source_file"] = path.name
                combined["warnings"] = parsed_ts.get("warnings", [])
                combined["diagnostics"] = parsed_ts.get("diagnostics", [])
                ts_data[well_name] = combined
                diagnostics.extend(self._from_parser(parsed_ts, path.name, well_name))
                changed_files.append(path.name)

            missing_wells = [well for well in wells if well not in ts_data]
            for well_name in missing_wells:
                diagnostics.append(
                    ExtractionDiagnostic(
                        severity="warning",
                        message=f"Tech Sheet not found for {well_name}.",
                        action="Select the Tech Sheet workbook for this well when available.",
                        can_continue=True,
                        affected_data="TMT data was retained; Tech Sheet-dependent calculations may be unavailable",
                    )
                )

            sources = {
                "tmt_file": tmt_path.name,
                "tech_sheets": [
                    {"well_name": well, "file": data.get("source_file", "")}
                    for well, data in ts_data.items()
                ],
            }
            document = build_pad_data_document(
                ttmt_data,
                ts_data,
                sources,
                diagnostics=[diagnostic.to_dict() for diagnostic in diagnostics],
            )
            document["source_manifest"] = manifest
            changes = compare_records(previous_document, document) if previous_document else None
            if changes and changes["removed"]:
                previous_records = _record_values(previous_document)
                document["refresh"] = {
                    "added": changes["added"],
                    "changed": changes["changed"],
                    "unchanged": changes["unchanged"],
                    "removed_candidates": [
                        {
                            "record_id": record_id,
                            "status": "retained_unconfirmed",
                            "record": previous_records[record_id],
                        }
                        for record_id in changes["removed"]
                    ],
                }
            summary = {
                "pad_name": ttmt_data.get("list_tab", {}).get("pad_name"),
                "well_count": len(wells),
                "tech_sheet_count": len(ts_data),
                "missing_tech_sheets": len(missing_wells),
                "warning_count": sum(d.severity == "warning" for d in diagnostics),
                "data_error_count": sum(d.severity == "data_error" for d in diagnostics),
                "software_error_count": sum(
                    d.severity == "software_error" for d in diagnostics
                ),
                "reused_tmt": reused_tmt,
                "reused_tech_sheets": reused_files,
                "reprocessed_tech_sheets": changed_files,
            }
            return ExtractionResult(document, diagnostics, summary, changes)
        except ExtractionFailure:
            raise
        except Exception as exc:
            diagnostic = ExtractionDiagnostic(
                severity="software_error",
                message="An unexpected application error occurred while processing the workbook.",
                action="Keep the source files unchanged and report this issue for a software correction.",
                can_continue=False,
                affected_data="the current extraction was not exported",
                file=tmt_path.name,
                technical_details=traceback.format_exc(),
            )
            raise ExtractionFailure([diagnostic]) from exc

    def _manifest(self, tmt_path: Path, tech_paths: List[Path]) -> Dict[str, Any]:
        return {
            "tmt": {"file": tmt_path.name, "sha256": self._file_hash(tmt_path)},
            "tech_sheets": [
                {"file": path.name, "sha256": self._file_hash(path)}
                for path in tech_paths
            ],
        }

    @staticmethod
    def _file_hash(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for block in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    @staticmethod
    def _from_parser(
        parsed: Dict[str, Any],
        file_name: str,
        well_name: str,
    ) -> List[ExtractionDiagnostic]:
        results = []
        for item in parsed.get("diagnostics", []) or []:
            diagnostic = ExtractionDiagnostic.from_dict(item)
            results.append(
                ExtractionDiagnostic(
                    **{
                        **diagnostic.to_dict(),
                        "file": diagnostic.file or file_name,
                        "technical_details": diagnostic.technical_details,
                    }
                )
            )
        for warning in parsed.get("warnings", []) or []:
            if not any(item.message in warning for item in results):
                results.append(
                    diagnostic_from_legacy_warning(
                        str(warning),
                        file=file_name,
                        worksheet=well_name if well_name != "TMT" else None,
                    )
                )
        return results

    @staticmethod
    def _file_error(
        file_name: str,
        exc: Exception,
        *,
        can_continue: bool = True,
    ) -> ExtractionDiagnostic:
        return ExtractionDiagnostic(
            severity="data_error",
            message="The selected workbook could not be read as a valid Excel file.",
            action="Check that the file is a supported, uncorrupted Excel workbook and retry.",
            can_continue=can_continue,
            affected_data=(
                "the workbook was not extracted"
                if not can_continue
                else "this Tech Sheet was skipped; the well remains incomplete"
            ),
            file=file_name,
            technical_details=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )

    @staticmethod
    def _software_error(file_name: str, exc: Exception) -> ExtractionDiagnostic:
        return ExtractionDiagnostic(
            severity="software_error",
            message="An unexpected application error occurred while processing this Tech Sheet.",
            action="Keep the source workbook unchanged and report this issue for a software correction.",
            can_continue=True,
            affected_data="this Tech Sheet was skipped; the remaining well extractions continue",
            file=file_name,
            technical_details=f"{type(exc).__name__}: {exc}\n{traceback.format_exc()}",
        )


def matching_wells(file_name: str, well_names: Iterable[str]) -> List[str]:
    base_tokens = re.findall(r"[a-z0-9]+", Path(file_name).stem.casefold())
    matches = []
    for well_name in well_names:
        well_tokens = re.findall(r"[a-z0-9]+", str(well_name).casefold())
        if not well_tokens:
            continue
        width = len(well_tokens)
        if any(
            base_tokens[index : index + width] == well_tokens
            for index in range(len(base_tokens) - width + 1)
        ):
            matches.append(str(well_name))
    return matches


def compare_records(
    previous: Optional[Dict[str, Any]],
    current: Dict[str, Any],
) -> Dict[str, List[str]]:
    if not previous:
        return {"added": [], "changed": [], "unchanged": [], "removed": []}

    old_records = _record_index(previous)
    new_records = _record_index(current)
    added = sorted(key for key in new_records if key not in old_records)
    removed = sorted(key for key in old_records if key not in new_records)
    changed = sorted(
        key
        for key in old_records.keys() & new_records.keys()
        if old_records[key] != new_records[key]
    )
    unchanged = sorted(
        key
        for key in old_records.keys() & new_records.keys()
        if old_records[key] == new_records[key]
    )
    return {"added": added, "changed": changed, "unchanged": unchanged, "removed": removed}


def _record_index(document: Dict[str, Any]) -> Dict[str, str]:
    return {
        identity: json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)
        for identity, value in _record_values(document).items()
    }


def _record_values(document: Dict[str, Any]) -> Dict[str, Any]:
    records: Dict[str, Any] = {}

    def add(identity: str, value: Any) -> None:
        records[identity] = value

    pad = document.get("pad", {})
    for well in pad.get("wells", []):
        well_name = well.get("name", "")
        add(f"pad.wells:{well_name}", well)
    for chemical in pad.get("chemicals", []):
        position = chemical.get("source_column") or chemical.get("name", "")
        add(f"pad.chemicals:{position}", chemical)
    for collection in ("loads", "stages", "time_log"):
        rows = pad.get("sand", {}).get(collection, []) if collection != "time_log" else pad.get("time_log", [])
        for row in rows:
            source_row = row.get("source_row")
            if collection == "stages":
                identity = (
                    f"pad.stages:{row.get('well_name')}:"
                    f"{row.get('stage_number')}:{source_row}"
                )
            elif collection == "time_log":
                identity = (
                    f"pad.time_log:{row.get('well_name')}:"
                    f"{row.get('stage_number')}:{row.get('attempt')}:"
                    f"{row.get('timestamp')}:{source_row}"
                )
            elif collection == "loads":
                identity = (
                    f"pad.loads:{row.get('load_number')}:"
                    f"{row.get('si_id')}:{row.get('bol_ticket')}:"
                    f"{row.get('box_number')}:{source_row}"
                )
            elif source_row is not None:
                identity = f"pad.{collection}:{source_row}"
            else:
                identity = f"pad.{collection}:{hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()}"
            add(identity, row)

    for sheet in document.get("tech_sheets", []):
        well = sheet.get("well_name", "")
        for address, value in (sheet.get("info_cells", {}) or {}).items():
            add(f"tech.{well}.info:{address}", value)
        for collection in ("chemical_stages", "database_rows", "design_rows"):
            rows = sheet.get(collection, [])
            if collection.startswith("database"):
                rows = (sheet.get("database", {}) or {}).get("rows", [])
            elif collection == "design_rows":
                rows = (sheet.get("database", {}) or {}).get("design_rows", [])
            for row in rows:
                source_row = row.get("source_row")
                if collection == "chemical_stages":
                    identity = (
                        f"tech.{well}.chemical_stages:"
                        f"{row.get('stage_number')}:{source_row}"
                    )
                elif source_row is not None:
                    identity = f"tech.{well}.{collection}:{source_row}"
                else:
                    identity = f"tech.{well}.{collection}:{hashlib.sha256(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()}"
                add(identity, row)
    return records