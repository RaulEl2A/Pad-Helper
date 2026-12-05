"""Versioned JSON storage for parsed Pad Helper operational data."""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


SCHEMA_VERSION = 2


def build_pad_data_document(
    ttmt_data: Dict[str, Any],
    ts_data: Dict[str, Any],
    sources: Optional[Dict[str, Any]] = None,
    diagnostics: Optional[List[str]] = None,
) -> Dict[str, Any]:
    sources = sources or {}
    list_tab = (ttmt_data or {}).get("list_tab", {})
    well_details = {
        str(row.get("well_name", "")).strip(): row
        for row in list_tab.get("well_details", [])
    }
    completed = (ttmt_data or {}).get("sandinfo_completed", {}).get(
        "completed_by_well", {}
    )
    wells = []
    for well_name in list_tab.get("wells", []):
        name = str(well_name).strip()
        detail = well_details.get(name, {})
        wells.append(
            {
                "name": name,
                "field_ticket": detail.get("field_ticket") or None,
                "api": detail.get("well_api") or None,
                "planned_stages": _number(
                    list_tab.get("stages_per_well", {}).get(name)
                ),
                "completed_stages": _number(completed.get(name)),
            }
        )

    chemicals = []
    for chemical in (ttmt_data or {}).get("chemdispatch_tab", {}).get(
        "chemicals", []
    ):
        chemicals.append(
            {
                "name": _text(chemical.get("name")),
                "code": _text(chemical.get("code")),
                "source_column": chemical.get("column_letter"),
                "last_stage_used_amount": _number(
                    chemical.get("last_stage_used_amount")
                ),
                "quantity": {
                    "value": _number(chemical.get("current_gallons")),
                    "unit": None,
                },
            }
        )

    sandbol = (ttmt_data or {}).get("sandbol_tab", {})
    sandinfo = (ttmt_data or {}).get("sandinfo_stage_data", {})
    sand_stages = [
        {
            "source_row": _number(row.get("source_row")),
            "well_name": _text(row.get("well_name")),
            "stage_number": _number(row.get("stage_number")),
            "design": {
                "value": _number(row.get("design_mass")),
                "unit": "lb",
            },
            "actual": {
                "value": _number(row.get("actual_mass")),
                "unit": "lb",
            },
        }
        for row in sandinfo.get("stage_rows", [])
    ]
    time_log = [
        {
            "source_row": _number(row.get("source_row")),
            "well_name": _text(row.get("well_name")),
            "stage_number": _number(row.get("stage_number")),
            "attempt": _json_value(row.get("attempt")),
            "party": _text(row.get("party")),
            "event": _text(row.get("main_event")),
            "time_type": _text(row.get("time_type")),
            "complete": _text(row.get("complete")),
            "timestamp": _json_value(row.get("date_time")),
            "duration": {"value": _number(row.get("duration")), "unit": "min"},
        }
        for row in (ttmt_data or {}).get("timelog_data", {}).get("rows", [])
    ]

    tech_sheets = []
    source_rows = []
    for well_name, well_data in (ts_data or {}).items():
        chem_tab = (well_data or {}).get("chem_tab", {})
        database_data = dict(well_data.get("database_tab", {}) or {})
        database_data.setdefault(
            "chemical_column_pairs",
            [
                {"design_column": design, "database_column": actual}
                for design, actual in zip(
                    _excel_columns("AI", "BB"),
                    _excel_columns("EJ", "FC"),
                )
            ],
        )
        chemical_names = [
            _text(name) for name in chem_tab.get("chemical_names", [])
        ]
        source_chemical_columns = chem_tab.get("chemical_columns", {}) or {}
        chemical_stages = []
        for row in chem_tab.get("stage_strap_rows", []) or []:
            usage = row.get("usage", {}) or {}
            chemical_stages.append(
                {
                    "stage_number": _number(row.get("stage_number")),
                    "source_row": _number(row.get("excel_row")),
                    "usage": [_number(usage.get(name)) for name in chemical_names],
                }
            )

        tech_sheets.append(
            {
                "well_name": str(well_name).strip(),
                "source_file": _text(well_data.get("source_file")),
                "info_cells": _json_value(
                    (well_data.get("info_tab", {}) or {}).get("cells", {})
                ),
                "database": _json_value(database_data),
                "chemical_names": chemical_names,
                "chemical_positions": [
                    _number(source_chemical_columns.get(name))
                    for name in chemical_names
                ],
                "chemical_usage_units": {name: None for name in chemical_names},
                "chemical_stages": chemical_stages,
                "skipped_future_stage_rows": _number(
                    chem_tab.get("skipped_future_stage_rows")
                ),
                "pipe_sections": [
                    {
                        "pipe_type": _text(row.get("pipe_type")),
                        "top_depth_ft": _number(row.get("top_depth")),
                        "bottom_depth_ft": _number(row.get("bottom_depth")),
                        "capacity_factor_bbl_per_ft": _number(
                            row.get("capacity_factor")
                        ),
                    }
                    for row in well_data.get("pipe_sections", [])
                ],
                "survey": [
                    {
                        "measured_depth_ft": _number(
                            row.get("measured_depth")
                        ),
                        "inclination_deg": _number(row.get("inclination")),
                        "azimuth_deg": _number(row.get("azimuth")),
                    }
                    for row in well_data.get("survey_rows", [])
                ],
                "warnings": list(
                    well_data.get("warnings", chem_tab.get("warnings", [])) or []
                ),
            }
        )
        source_rows.append(
            {
                "well_name": str(well_name).strip(),
                "file": _text(well_data.get("source_file")),
            }
        )

    supplied_sources = sources.get("tech_sheets")
    if supplied_sources:
        source_rows = [
            {
                "well_name": _text(row.get("well_name")),
                "file": _text(row.get("file")),
            }
            for row in supplied_sources
        ]

    document = {
        "schema_version": SCHEMA_VERSION,
        "sources": {
            "tmt_file": _text(sources.get("tmt_file")),
            "tech_sheets": source_rows,
        },
        "pad": {
            "customer": _json_value(list_tab.get("customer")),
            "name": _json_value(list_tab.get("pad_name")),
            "total_planned_stages": _number(list_tab.get("total_stages")),
            "wells": wells,
            "chemicals": chemicals,
            "sand": {
                "on_location": {
                    "value": _number(sandbol.get("sand_on_location")),
                    "unit": None,
                },
                "load_ids": [
                    _text(value)
                    for value in sandbol.get("raw_loads", []) or []
                ],
                "loads": _json_value(sandbol.get("records", []) or []),
                "stages": sand_stages,
                "total_design_lb": _number(sandinfo.get("total_design")),
            },
            "time_log": time_log,
        },
        "tech_sheets": tech_sheets,
        "diagnostics": {
            "tmt": list((ttmt_data or {}).get("warnings", []) or []),
            "tmt_details": _json_value(
                (ttmt_data or {}).get("diagnostics", []) or []
            ),
            "tech_sheets": {
                str(well_name): _json_value(
                    well_data.get("diagnostics", []) or []
                )
                for well_name, well_data in (ts_data or {}).items()
            },
            "application": list(diagnostics or []),
        },
    }
    return _json_value(document)


def adapt_pad_data_document(
    document: Dict[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    _validate_document(document)
    pad = document["pad"]

    wells = pad.get("wells", [])
    well_names = [row["name"] for row in wells]
    stages_per_well = {
        row["name"]: row.get("planned_stages") for row in wells
    }
    completed_by_well = {
        row["name"]: row.get("completed_stages") for row in wells
    }
    list_tab = {
        "customer": pad.get("customer"),
        "pad_name": pad.get("name"),
        "wells": well_names,
        "well_details": [
            {
                "field_ticket": row.get("field_ticket") or "",
                "well_name": row["name"],
                "well_api": row.get("api") or "",
                "stage_count": row.get("planned_stages"),
            }
            for row in wells
        ],
        "well_count": len(well_names),
        "stages_per_well": stages_per_well,
        "total_stages": pad.get("total_planned_stages"),
    }

    chemicals = [
        {
            "name": row.get("name") or "",
            "current_gallons": (row.get("quantity") or {}).get("value"),
            "code": row.get("code") or "",
            "column_letter": row.get("source_column"),
            "column_index": (
                _column_number(row["source_column"]) - 1
                if row.get("source_column")
                else None
            ),
            "last_stage_used_amount": row.get("last_stage_used_amount"),
        }
        for row in pad.get("chemicals", [])
    ]

    sand = pad.get("sand", {})
    load_ids = [str(value) for value in sand.get("load_ids", [])]
    load_counts: Dict[str, int] = {}
    for load_id in load_ids:
        load_counts[load_id] = load_counts.get(load_id, 0) + 1
    sand_warnings: List[str] = []
    sand_stage_rows = [
        {
            "source_row": row.get("source_row"),
            "well_name": row.get("well_name") or "",
            "stage_number": row.get("stage_number"),
            "design_mass": (row.get("design") or {}).get("value"),
            "actual_mass": (row.get("actual") or {}).get("value"),
        }
        for row in sand.get("stages", [])
    ]

    ttmt_data = {
        "list_tab": list_tab,
        "chemdispatch_tab": {
            "chemical_count": len(chemicals),
            "chemicals": chemicals,
        },
        "sandbol_tab": {
            "sand_on_location": (sand.get("on_location") or {}).get("value"),
            "records": list(sand.get("loads", []) or []),
            "raw_loads": load_ids,
            "cleaned_loads": sorted(load_counts),
            "cleaned_load_count": len(load_counts),
            "warnings": sand_warnings,
        },
        "sandinfo_completed": {
            "completed_by_well": completed_by_well,
            "total_completed_stages": _sum_or_none(completed_by_well.values()),
        },
        "sandinfo_stage_data": {
            "total_design": sand.get("total_design_lb"),
            "actual_pumped_total": (
                _sum_or_none(row.get("actual_mass") for row in sand_stage_rows)
                if sand_stage_rows
                else None
            ),
            "stage_rows": sand_stage_rows,
        },
        "timelog_data": {
            "rows": [
                {
                    "source_row": row.get("source_row"),
                    "well_name": row.get("well_name") or "",
                    "stage_number": row.get("stage_number"),
                    "attempt": row.get("attempt"),
                    "party": row.get("party") or "",
                    "main_event": row.get("event") or "",
                    "time_type": row.get("time_type") or "",
                    "complete": row.get("complete") or "",
                    "date_time": row.get("timestamp"),
                    "start_time": row.get("timestamp"),
                    "duration": (row.get("duration") or {}).get("value"),
                }
                for row in pad.get("time_log", [])
            ]
        },
        "warnings": list(document.get("diagnostics", {}).get("tmt", []) or []),
        "diagnostics": list(
            document.get("diagnostics", {}).get("tmt_details", []) or []
        ),
    }

    ts_data: Dict[str, Any] = {}
    for sheet in document.get("tech_sheets", []):
        chemical_names = list(sheet.get("chemical_names", []) or [])
        chemical_columns = {
            name: index
            for name, index in zip(
                chemical_names,
                sheet.get("chemical_positions", [None] * len(chemical_names)),
            )
            if index is not None
        }
        stage_rows = []
        usage_by_stage: Dict[str, Dict[str, Any]] = {}
        for row in sheet.get("chemical_stages", []):
            if "usage" in row:
                usage = dict(zip(chemical_names, row.get("usage", [])))
            else:
                usage = {
                    item.get("name", ""): item.get("value")
                    for item in row.get("chemicals", [])
                }
            stage_number = row.get("stage_number")
            stage_rows.append(
                {
                    "stage_number": stage_number,
                    "excel_row": row.get("source_row"),
                    "usage": usage,
                    "has_stage_activity": any(
                        _number(value) is not None and _number(value) > 0
                        for value in usage.values()
                    ),
                }
            )
            usage_by_stage[_stage_key(stage_number)] = usage

        ts_data[sheet["well_name"]] = {
            "info_tab": {"cells": dict(sheet.get("info_cells", {}) or {})},
            "database_tab": dict(sheet.get("database", {}) or {}),
            "pipe_sections": [
                {
                    "pipe_type": row.get("pipe_type") or "",
                    "top_depth": row.get("top_depth_ft"),
                    "bottom_depth": row.get("bottom_depth_ft"),
                    "capacity_factor": row.get("capacity_factor_bbl_per_ft"),
                }
                for row in sheet.get("pipe_sections", [])
            ],
            "survey_rows": [
                {
                    "measured_depth": row.get("measured_depth_ft"),
                    "inclination": row.get("inclination_deg"),
                    "azimuth": row.get("azimuth_deg"),
                }
                for row in sheet.get("survey", [])
            ],
            "chem_tab": {
                "chemical_names": chemical_names,
                "chemical_columns": chemical_columns,
                "stage_strap_rows": stage_rows,
                "usage_by_stage": usage_by_stage,
                "stage_count": len(stage_rows),
                "chemical_count": len(chemical_names),
                "skipped_future_stage_rows": sheet.get(
                    "skipped_future_stage_rows", 0
                ),
                "warnings": list(sheet.get("warnings", []) or []),
            },
            "source_file": sheet.get("source_file") or "",
            "diagnostics": list(
                document.get("diagnostics", {})
                .get("tech_sheets", {})
                .get(sheet["well_name"], [])
                or []
            ),
        }

    return ttmt_data, ts_data


def save_pad_data_file(path: str | Path, document: Dict[str, Any]) -> None:
    _validate_document(document)
    Path(path).write_text(
        json.dumps(_json_value(document), indent=2, ensure_ascii=False, allow_nan=False)
        + "\n",
        encoding="utf-8",
    )


def load_pad_data_file(path: str | Path) -> Dict[str, Any]:
    try:
        document = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read Pad Helper JSON: {exc}") from exc
    _validate_document(document)
    return document


def _validate_document(document: Any) -> None:
    if not isinstance(document, dict):
        raise ValueError("Pad Helper JSON must contain a JSON object.")
    schema_version = document.get("schema_version")
    if schema_version not in (1, SCHEMA_VERSION):
        raise ValueError(
            f"Unsupported Pad Helper JSON schema version: "
            f"{schema_version!r}"
        )
    pad = document.get("pad")
    if not isinstance(pad, dict) or not isinstance(pad.get("wells"), list):
        raise ValueError("Pad Helper JSON is missing the pad.wells array.")
    _validate_numeric_value(
        pad.get("total_planned_stages"), "total planned stages"
    )

    well_names = []
    for well in pad["wells"]:
        if not isinstance(well, dict) or not isinstance(well.get("name"), str):
            raise ValueError("Each pad well must have a string name.")
        name = well["name"].strip()
        if not name:
            raise ValueError("Pad well names cannot be blank.")
        if name in well_names:
            raise ValueError(f"Duplicate TMT well association: {name}")
        well_names.append(name)
        _validate_numeric_value(well.get("planned_stages"), "planned stages")
        _validate_numeric_value(well.get("completed_stages"), "completed stages")

    well_name_set = set(well_names)
    for collection_name in ("chemicals", "time_log"):
        if not isinstance(pad.get(collection_name, []), list):
            raise ValueError(f"pad.{collection_name} must be an array.")

    for chemical in pad.get("chemicals", []):
        if not isinstance(chemical, dict):
            raise ValueError("Each pad chemical must be an object.")
        source_column = chemical.get("source_column")
        if source_column is not None and not isinstance(source_column, str):
            raise ValueError("Chemical source_column must be a string or null.")
        _validate_measurement(
            chemical.get("quantity"),
            "chemical quantity",
            allowed_units=(None, "gal", "lb"),
        )
        _validate_numeric_value(
            chemical.get("last_stage_used_amount"),
            "last-stage chemical usage",
        )

    source_columns = [
        chemical.get("source_column")
        for chemical in pad.get("chemicals", [])
        if chemical.get("source_column") is not None
    ]
    if source_columns:
        expected_columns = _excel_columns("I", "AG")
        if source_columns != expected_columns:
            raise ValueError(
                "ChemDispatch source columns must preserve the I:AG positions without gaps or shifts."
            )

    sand = pad.get("sand")
    if not isinstance(sand, dict):
        raise ValueError("Pad Helper JSON is missing the pad.sand object.")
    _validate_measurement(
        sand.get("on_location"),
        "sand on location",
        allowed_units=("lb", None),
    )
    if not isinstance(sand.get("loads", []), list):
        raise ValueError("pad.sand.loads must be an array.")
    for load in sand.get("loads", []):
        if not isinstance(load, dict):
            raise ValueError("Each SandBOL load must be an object.")
        _validate_numeric_value(load.get("source_row"), "SandBOL source row")
        for field in ("miles", "individual_box_weight", "remaining_sand"):
            _validate_numeric_value(load.get(field), f"SandBOL {field}")
        if not isinstance(load.get("missing_fields", []), list):
            raise ValueError("SandBOL missing_fields must be an array.")
        if not isinstance(load.get("invalid_values", {}), dict):
            raise ValueError("SandBOL invalid_values must be an object.")
    if not isinstance(sand.get("stages", []), list):
        raise ValueError("pad.sand.stages must be an array.")
    for stage in sand.get("stages", []):
        if not isinstance(stage, dict):
            raise ValueError("Each sand stage must be an object.")
        _validate_well_reference(stage.get("well_name"), well_name_set, "sand stage")
        _validate_numeric_value(stage.get("stage_number"), "sand stage number")
        _validate_measurement(stage.get("design"), "sand design", ("lb",))
        _validate_measurement(stage.get("actual"), "actual sand", ("lb",))

    for row in pad.get("time_log", []):
        if not isinstance(row, dict):
            raise ValueError("Each time-log row must be an object.")
        _validate_well_reference(row.get("well_name"), well_name_set, "time log")
        _validate_numeric_value(row.get("stage_number"), "time-log stage number")
        if row.get("timestamp") is not None and not isinstance(
            row.get("timestamp"), str
        ):
            raise ValueError("time-log timestamp must be a string or null.")
        _validate_measurement(row.get("duration"), "time-log duration", ("min",))

    tech_sheets = document.get("tech_sheets", [])
    if not isinstance(tech_sheets, list):
        raise ValueError("tech_sheets must be an array.")
    matched_wells = set()
    for sheet in tech_sheets:
        if not isinstance(sheet, dict):
            raise ValueError("Each Tech Sheet entry must be an object.")
        well_name = sheet.get("well_name")
        if not isinstance(well_name, str) or well_name not in well_names:
            raise ValueError(
                f"Tech Sheet well {well_name!r} is not present in the TMT well list."
            )
        if well_name in matched_wells:
            raise ValueError(f"More than one Tech Sheet is associated with {well_name}.")
        matched_wells.add(well_name)
        if not isinstance(sheet.get("chemical_stages", []), list):
            raise ValueError("tech_sheets.chemical_stages must be an array.")
        if not isinstance(sheet.get("pipe_sections", []), list):
            raise ValueError("tech_sheets.pipe_sections must be an array.")
        if not isinstance(sheet.get("survey", []), list):
            raise ValueError("tech_sheets.survey must be an array.")
        for stage in sheet.get("chemical_stages", []):
            if not isinstance(stage, dict):
                raise ValueError("Each Tech Sheet chemical stage must be an object.")
            _validate_numeric_value(stage.get("stage_number"), "Tech Sheet stage number")
            if "usage" in stage:
                usage = stage.get("usage")
                if not isinstance(usage, list):
                    raise ValueError("Tech Sheet stage usage must be an array.")
                if schema_version == SCHEMA_VERSION and len(usage) != len(
                    sheet.get("chemical_names", [])
                ):
                    raise ValueError(
                        "Tech Sheet stage usage length must match chemical_names."
                    )
                for value in usage:
                    _validate_numeric_value(value, "chemical usage")
            else:
                chemicals = stage.get("chemicals", [])
                if not isinstance(chemicals, list):
                    raise ValueError("Tech Sheet stage chemicals must be an array.")
                for chemical in chemicals:
                    if not isinstance(chemical, dict):
                        raise ValueError("Each Tech Sheet chemical usage must be an object.")
                    unit = chemical.get("unit")
                    if unit not in (None, "gal", "lb"):
                        raise ValueError(
                            f"Unsupported Tech Sheet chemical unit: {unit!r}."
                        )
                    _validate_numeric_value(chemical.get("value"), "chemical usage")
        if schema_version == SCHEMA_VERSION:
            chemical_names = sheet.get("chemical_names", [])
            if not isinstance(chemical_names, list) or not all(
                isinstance(name, str) for name in chemical_names
            ):
                raise ValueError("Tech Sheet chemical_names must be an array of strings.")
            if len(set(chemical_names)) != len(chemical_names):
                raise ValueError("Tech Sheet chemical_names cannot contain duplicates.")
            chemical_positions = sheet.get("chemical_positions", [])
            if not isinstance(chemical_positions, list) or len(
                chemical_positions
            ) != len(chemical_names):
                raise ValueError(
                    "Tech Sheet chemical_positions must align with chemical_names."
                )
            if any(
                position is not None
                and (not isinstance(position, int) or position < 1)
                for position in chemical_positions
            ):
                raise ValueError(
                    "Tech Sheet chemical positions must be positive Excel column numbers."
                )
            if len(set(chemical_positions)) != len(chemical_positions):
                raise ValueError("Tech Sheet chemical positions cannot be duplicated.")
            expected_pairs = [
                {"design_column": design, "database_column": actual}
                for design, actual in zip(
                    _excel_columns("AI", "BB"),
                    _excel_columns("EJ", "FC"),
                )
            ]
            database = sheet.get("database", {}) or {}
            if database.get("chemical_column_pairs") != expected_pairs:
                raise ValueError(
                    "Tech Sheet chemical column map must preserve AI:BB to EJ:FC positions."
                )
            if not isinstance(sheet.get("info_cells", {}), dict):
                raise ValueError("Tech Sheet info_cells must be an object.")
            if not isinstance(database.get("rows", []), list):
                raise ValueError("Tech Sheet database rows must be an array.")
            for row in database.get("rows", []):
                if not isinstance(row, dict):
                    raise ValueError("Each Database row must be an object.")
                _validate_numeric_value(row.get("source_row"), "Database source row")
                actual_values = row.get("actual_chemical_values", {})
                if not isinstance(actual_values, dict):
                    raise ValueError("Database actual_chemical_values must be an object.")
                for value in actual_values.values():
                    _validate_numeric_value(value, "Database actual chemical usage")
                if not isinstance(row.get("invalid_actual_chemical_values", {}), dict):
                    raise ValueError(
                        "Database invalid_actual_chemical_values must be an object."
                    )
        for section in sheet.get("pipe_sections", []):
            if not isinstance(section, dict):
                raise ValueError("Each Tech Sheet pipe section must be an object.")
            _validate_numeric_value(section.get("top_depth_ft"), "pipe top depth")
            _validate_numeric_value(section.get("bottom_depth_ft"), "pipe bottom depth")
            _validate_numeric_value(
                section.get("capacity_factor_bbl_per_ft"), "pipe capacity factor"
            )
        for survey_row in sheet.get("survey", []):
            if not isinstance(survey_row, dict):
                raise ValueError("Each Tech Sheet survey row must be an object.")
            _validate_numeric_value(
                survey_row.get("measured_depth_ft"), "survey measured depth"
            )
            _validate_numeric_value(
                survey_row.get("inclination_deg"), "survey inclination"
            )
            _validate_numeric_value(survey_row.get("azimuth_deg"), "survey azimuth")


def _validate_measurement(
    measurement: Any,
    label: str,
    allowed_units: Tuple[Optional[str], ...],
) -> None:
    if not isinstance(measurement, dict):
        raise ValueError(f"{label} must contain a value and unit.")
    if measurement.get("unit") not in allowed_units:
        raise ValueError(
            f"Unsupported unit for {label}: {measurement.get('unit')!r}."
        )
    _validate_numeric_value(measurement.get("value"), label)


def _validate_numeric_value(value: Any, label: str) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number or null.")
    if not math.isfinite(value):
        raise ValueError(f"{label} must be finite.")


def _validate_well_reference(value: Any, well_names: set[str], label: str) -> None:
    if value and value not in well_names:
        raise ValueError(f"{label} references unknown well {value!r}.")


def _number(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _sum_or_none(values: Any) -> Optional[float]:
    numbers = [_number(value) for value in values]
    if any(value is None for value in numbers):
        return None
    return sum(numbers)


def _text(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _stage_key(value: Any) -> str:
    number = _number(value)
    if isinstance(number, int):
        return str(number)
    return "" if value is None else str(value).strip()


def _excel_columns(start: str, end: str) -> List[str]:
    def number(column: str) -> int:
        result = 0
        for character in column:
            result = result * 26 + ord(character.upper()) - 64
        return result

    def name(index: int) -> str:
        value = ""
        while index:
            index, remainder = divmod(index - 1, 26)
            value = chr(65 + remainder) + value
        return value

    return [name(index) for index in range(number(start), number(end) + 1)]


def _column_number(column: str) -> int:
    result = 0
    for character in column:
        result = result * 26 + ord(character.upper()) - 64
    return result


def _json_value(value: Any) -> Any:
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    try:
        import pandas as pd

        if pd.isna(value):
            return None
    except (ImportError, TypeError, ValueError):
        pass
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if hasattr(value, "item"):
        return _json_value(value.item())
    raise TypeError(f"Value of type {type(value).__name__} is not JSON serializable.")