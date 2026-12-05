from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from logic.diagnostics import ExtractionDiagnostic


class TTMTParser:
    REQUIRED_SHEETS = [
        "List", "ChemDispatch", "SetUp", "SandBOL",
        "SandInfo", "strapCharts", "TimeLog",
    ]

    def __init__(
        self,
        workbook_sheets: Dict[str, pd.DataFrame],
        file_path: str = "",
    ) -> None:
        self.sheets = workbook_sheets
        self.file_path = Path(file_path).name if file_path else None
        self.warnings: List[str] = []
        self.diagnostics: List[ExtractionDiagnostic] = []

    def validate_required_sheets(self):
        missing = []
        for sheet_name in self.REQUIRED_SHEETS:
            if sheet_name not in self.sheets:
                missing.append(sheet_name)
        return missing

    def validate_required_columns(self) -> List[str]:
        minimum_columns = {
            "List": 10,
            "ChemDispatch": self._column_number("AG"),
            "SandBOL": self._column_number("M"),
            "SandInfo": 9,
            "TimeLog": 19,
        }
        warnings = []
        for sheet_name, minimum in minimum_columns.items():
            df = self.sheets.get(sheet_name)
            if df is not None and len(df.columns) < minimum:
                warnings.append(
                    f"{sheet_name} has {len(df.columns)} columns; "
                    f"the parser reads through column {minimum}."
                )
                self.diagnostics.append(
                    ExtractionDiagnostic(
                        severity="data_error",
                        message=(
                            f"Worksheet has {len(df.columns)} columns, but "
                            f"the extraction needs columns through {minimum}."
                        ),
                        action="Check the workbook template and restore the expected columns.",
                        can_continue=True,
                        affected_data="values beyond the available columns were left missing",
                        file=self.file_path,
                        worksheet=sheet_name,
                    )
                )
        return warnings

    def parse_list_tab(self) -> Dict[str, Any]:
        df = self.sheets["List"]
        customer = self._cell(df, 22, 1)
        pad_name = self._cell(df, 2, 1)
        wells = []
        well_details = []
        stages_per_well = {}
        row = 2

        while row < len(df):
            field_ticket = self._cell(df, row, 2)
            well_name = self._cell(df, row, 3)
            well_api = self._cell(df, row, 4)
            stage_count = self._cell(df, row, 9)
            if self._is_blank(well_name):
                break

            well_name_text = str(well_name).strip()
            stage_count_value = self._safe_float(
                stage_count,
                f"List row {row + 1}, column 10 (stage count)",
            )
            if well_name_text in stages_per_well:
                message = (
                    f"Duplicate well record in List: {well_name_text} "
                    f"at row {row + 1}."
                )
                self.warnings.append(message)
                self._add_diagnostic(
                    "List",
                    f"D{row + 1}",
                    f"Well {well_name_text!r} is listed more than once.",
                    "Remove the duplicate well row or correct its identifier; extraction retained both source rows.",
                    severity="data_error",
                    affected_data="well-to-stage associations may be ambiguous",
                )
            wells.append(well_name_text)
            stages_per_well[well_name_text] = stage_count_value
            well_details.append({
                "field_ticket": self._safe_text(field_ticket),
                "well_name": well_name_text,
                "well_api": self._safe_text(well_api),
                "stage_count": stage_count_value,
            })
            row += 1

        return {
            "customer": customer,
            "pad_name": pad_name,
            "wells": wells,
            "well_details": well_details,
            "well_count": len(wells),
            "stages_per_well": stages_per_well,
            "total_stages": self._safe_sum(list(stages_per_well.values())),
        }

    def parse_chemdispatch_tab(self) -> Dict[str, Any]:
        df = self.sheets["ChemDispatch"]
        first_column = self._column_number("I")
        last_column = self._column_number("AG")
        label_rows = [
            row
            for row in range(len(df))
            if self._normalize_label(self._cell(df, row, 7))
            == "laststageusedamount"
        ]
        last_amount_row = label_rows[0] if len(label_rows) == 1 else None
        if not label_rows:
            self._add_diagnostic(
                "ChemDispatch",
                "H",
                "The Last Stage Used Amount label was not found in column H.",
                "Check the ChemDispatch label in column H; chemical usage was left missing.",
                severity="warning",
                affected_data="last-stage usage is unavailable",
            )
        elif len(label_rows) > 1:
            self._add_diagnostic(
                "ChemDispatch",
                "H",
                "The Last Stage Used Amount label appears more than once in column H.",
                "Keep one authoritative label; usage values were left missing.",
                severity="data_error",
                affected_data="last-stage usage is unavailable",
            )

        chemicals = []
        for col in range(first_column - 1, last_column):
            chemical_name = self._safe_text(self._cell(df, 1, col))
            current_gallons = (
                self._safe_float(
                    self._cell(df, 3, col),
                    f"ChemDispatch row 4, column {col + 1} (current quantity)",
                )
                if chemical_name
                else None
            )
            used_amount = (
                self._safe_float(
                    self._cell(df, last_amount_row, col),
                    f"ChemDispatch row {last_amount_row + 1}, column {col + 1} (last stage used amount)",
                )
                if last_amount_row is not None and chemical_name
                and not self._is_blank(self._cell(df, last_amount_row, col))
                else None
            )
            chemicals.append({
                "name": chemical_name,
                "current_gallons": current_gallons,
                "code": self._cell(df, 10, col),
                "column_index": col,
                "column_letter": self._excel_column(col + 1),
                "last_stage_used_amount": used_amount,
            })

        return {
            "chemical_count": sum(bool(chemical["name"]) for chemical in chemicals),
            "chemical_slot_count": len(chemicals),
            "last_stage_used_amount_row": (
                last_amount_row + 1 if last_amount_row is not None else None
            ),
            "chemicals": chemicals,
        }

    def parse_sandbol_tab(self) -> Dict[str, Any]:
        df = self.sheets["SandBOL"]
        sand_on_location = self._safe_float(
            self._cell(df, 10, 10),
            "SandBOL row 11, column 11 (sand on location)",
        )
        raw_loads = []
        records = []
        row = 12

        while row < len(df):
            load_number = self._cell(df, row, 5)
            if self._is_blank(load_number):
                break
            values = {
                "si_id": self._cell(df, row, 1),
                "arrival_datetime": self._cell(df, row, 2),
                "origin_facility": self._cell(df, row, 3),
                "miles": self._cell(df, row, 4),
                "load_number": load_number,
                "purchase_order": self._cell(df, row, 6),
                "propx_id": self._cell(df, row, 7),
                "bol_ticket": self._cell(df, row, 8),
                "individual_box_weight": self._cell(df, row, 9),
                "remaining_sand": self._cell(df, row, 10),
                "box_number": self._cell(df, row, 11),
                "carrier": self._cell(df, row, 12),
            }
            raw_values = dict(values)
            invalid_values = {}
            numeric_fields = {
                "miles": (4, "miles"),
                "individual_box_weight": (9, "individual box weight"),
                "remaining_sand": (10, "remaining sand"),
            }
            for field, (column, field_label) in numeric_fields.items():
                raw_value = values[field]
                if self._is_blank(raw_value):
                    values[field] = None
                    continue
                parsed_value = self._safe_float(
                    raw_value,
                    f"SandBOL row {row + 1}, column {column + 1} ({field_label})",
                )
                if parsed_value is None:
                    invalid_values[field] = raw_value
                values[field] = parsed_value

            missing_fields = [
                field for field, value in values.items() if self._is_blank(value)
            ]
            field_columns = {
                "si_id": "B",
                "arrival_datetime": "C",
                "origin_facility": "D",
                "miles": "E",
                "load_number": "F",
                "purchase_order": "G",
                "propx_id": "H",
                "bol_ticket": "I",
                "individual_box_weight": "J",
                "remaining_sand": "K",
                "box_number": "L",
                "carrier": "M",
            }
            for field in missing_fields:
                # An emptied box may legitimately have a blank remaining-sand cell.
                # Preserve the source null and do not suppress invalid nonblank values.
                if field == "remaining_sand" and self._is_blank(raw_values[field]):
                    continue
                self._add_diagnostic(
                    "SandBOL",
                    f"{field_columns[field]}{row + 1}",
                    f"SandBOL record is missing {field.replace('_', ' ')}.",
                    "Complete this record if the source workbook requires the field.",
                    severity="warning",
                    affected_data="the load record was retained with this field missing",
                )
            records.append(
                {
                    "source_row": row + 1,
                    **values,
                    "raw_values": raw_values,
                    "invalid_values": invalid_values,
                    "missing_fields": missing_fields,
                }
            )
            raw_loads.append(str(load_number).strip())
            row += 1

        counts = {}
        for load in raw_loads:
            counts[load] = counts.get(load, 0) + 1

        cleaned_loads = sorted(counts.keys())

        return {
            "sand_on_location": sand_on_location,
            "records": records,
            "raw_loads": raw_loads,
            "cleaned_loads": cleaned_loads,
            "cleaned_load_count": len(cleaned_loads),
            "warnings": [],
        }

    def parse_sandinfo_completed_stages(self) -> Dict[str, Any]:
        df = self.sheets["SandInfo"]
        list_wells = self._list_wells()
        completed_by_well = {well_name: None for well_name in list_wells}
        seen_wells = set()
        row = 2

        while row < len(df):
            well_name = self._cell(df, row, 1)
            completed_stage = self._cell(df, row, 2)
            if self._is_blank(well_name):
                break

            well_name_text = str(well_name).strip()
            if well_name_text.casefold() in {"total", "totals"}:
                break
            if well_name_text in list_wells:
                if well_name_text in seen_wells:
                    self._add_diagnostic(
                        "SandInfo",
                        f"B{row + 1}:C{row + 1}",
                        f"More than one completed-stage value was found for {well_name_text!r}.",
                        "Review duplicate rows; the last value is retained in the calculation-facing summary.",
                        severity="data_error",
                        affected_data="only the last completed-stage value is used by existing calculations",
                    )
                seen_wells.add(well_name_text)
                completed_by_well[well_name_text] = self._safe_float(
                    completed_stage,
                    f"SandInfo row {row + 1}, column 3 (completed stages)",
                )
            else:
                self._add_diagnostic(
                    "SandInfo",
                    f"B{row + 1}",
                    f"Well {well_name_text!r} is not present in the TMT List.",
                    "Check the well identifier and row order; this completion record was skipped.",
                    severity="data_error",
                    affected_data="completion value was not associated with a TMT well",
                )
            row += 1

        for well_name in list_wells:
            if well_name not in seen_wells:
                self._add_diagnostic(
                    "SandInfo",
                    None,
                    f"No completed-stage summary row was found for {well_name!r}.",
                    "Verify the well rows on SandInfo; the completed-stage value remains missing.",
                    severity="warning",
                    affected_data="completed stages for this well remain null",
                )

        return {
            "completed_by_well": completed_by_well,
            "total_completed_stages": self._safe_sum(list(completed_by_well.values())),
        }

    def parse_sandinfo_stage_data(self) -> Dict[str, Any]:
        df = self.sheets["SandInfo"]
        total_design = self._safe_float(
            self._cell(df, 4, 6),
            "SandInfo row 5, column 7 (total design)",
        )
        stage_rows = []
        actual_pumped_total = 0.0
        list_wells = set(self._list_wells())
        planned_stages = {}
        list_df = self.sheets.get("List")
        if list_df is not None:
            for list_row in range(2, len(list_df)):
                name = self._safe_text(self._cell(list_df, list_row, 3))
                if not name:
                    break
                count = self._safe_float(self._cell(list_df, list_row, 9))
                # A duplicate or invalid List entry is not a reliable stage limit.
                if name in planned_stages or count is None or count < 0 or not count.is_integer():
                    planned_stages[name] = None
                else:
                    planned_stages[name] = count
        row = 13

        while row < len(df):
            well_name = self._cell(df, row, 1)
            stage_number = self._cell(df, row, 2)
            design_mass = self._cell(df, row, 6)
            actual_mass = self._cell(df, row, 8)

            if self._is_blank(well_name):
                row += 1
                continue

            well_name_text = str(well_name).strip()
            if well_name_text.casefold() in {"total", "totals"}:
                break

            stage_number_value = self._safe_float(
                stage_number,
                f"SandInfo row {row + 1}, column 3 (stage number)",
            )
            # Ignore only unused template rows beyond a known planned stage count.
            # An explicit zero actual mass is required; unknown/invalid/nonzero
            # actual mass or a populated design cell must remain available.
            planned_count = planned_stages.get(well_name_text)
            if (
                planned_count is not None
                and stage_number_value is not None
                and stage_number_value > planned_count
                and self._is_blank(design_mass)
                and self._safe_float(actual_mass) == 0.0
            ):
                row += 1
                continue
            design_mass_value = self._safe_float(
                design_mass,
                f"SandInfo row {row + 1}, column 7 (design mass)",
            )
            actual_mass_value = self._safe_float(
                actual_mass,
                f"SandInfo row {row + 1}, column 9 (actual mass)",
            )
            if list_wells and well_name_text not in list_wells:
                self.warnings.append(
                    f"SandInfo row {row + 1} references well "
                    f"{well_name_text!r}, which is not listed on List."
                )
                self._add_diagnostic(
                    "SandInfo",
                    f"B{row + 1}",
                    f"Stage data references well {well_name_text!r}, which is not present in the TMT List.",
                    "Check the well identifier; this stage record remains unassociated.",
                    severity="data_error",
                    affected_data="stage values were retained but not associated to a listed well",
                )
            stage_rows.append({
                "source_row": row + 1,
                "well_name": well_name_text,
                "stage_number": stage_number_value,
                "design_mass": design_mass_value,
                "actual_mass": actual_mass_value,
            })
            actual_pumped_total += actual_mass_value or 0.0
            row += 1

        return {
            "total_design": self._safe_float(total_design),
            "actual_pumped_total": (
                None
                if not stage_rows
                or any(row.get("actual_mass") is None for row in stage_rows)
                else actual_pumped_total
            ),
            "stage_rows": stage_rows,
        }

    def parse_timelog_data(self) -> Dict[str, Any]:
        df = self.sheets["TimeLog"]
        rows = []
        known_wells = set(self._list_wells())
        completed_stage_keys = set()
        wells_with_completion_markers = set()
        # A stage may be marked complete on a later event row. Inspect the
        # whole TimeLog up to its stop marker before classifying blank durations.
        for scan_row in range(4, len(df)):
            scan_well = self._safe_text(self._cell(df, scan_row, 10))
            if scan_well.casefold() == "stop":
                break
            scan_stage = self._safe_float(self._cell(df, scan_row, 11))
            scan_complete = self._normalize_label(self._cell(df, scan_row, 16))
            if scan_well in known_wells and scan_stage is not None and scan_complete == "yes":
                completed_stage_keys.add((scan_well, scan_stage))
                wells_with_completion_markers.add(scan_well)
        # Cross-check completion counts when the summary is available. If the
        # markers do not account for every reported completion, preserve warnings.
        summary = self.sheets.get("SandInfo")
        if summary is not None:
            summary_counts = {}
            for scan_row in range(2, len(summary)):
                name = self._safe_text(self._cell(summary, scan_row, 1))
                if not name or name.casefold() in {"total", "totals"}:
                    break
                if name in summary_counts:
                    summary_counts[name] = None
                else:
                    summary_counts[name] = self._safe_float(self._cell(summary, scan_row, 2))
            for name, count in summary_counts.items():
                if name in known_wells:
                    observed = sum(1 for well, _ in completed_stage_keys if well == name)
                    if count is None or count != observed:
                        wells_with_completion_markers.discard(name)
                    elif count == 0:
                        wells_with_completion_markers.add(name)
        row = 4

        while row < len(df):
            well_name = self._cell(df, row, 10)
            # Column K contains the end-of-data marker for the TimeLog.
            if isinstance(well_name, str) and well_name.strip().casefold() == "stop":
                break
            raw_stage_number = self._cell(df, row, 11)
            attempt = self._cell(df, row, 12)
            party = self._cell(df, row, 13)
            main_event = self._cell(df, row, 14)
            time_type = self._cell(df, row, 15)
            complete = self._cell(df, row, 16)
            date_time = self._cell(df, row, 17)
            raw_duration = self._cell(df, row, 18)

            if all(
                self._is_blank(value)
                for value in (
                    well_name,
                    raw_stage_number,
                    attempt,
                    party,
                    main_event,
                    time_type,
                    complete,
                    date_time,
                    raw_duration,
                )
            ):
                row += 1
                continue

            stage_number = self._safe_float(
                raw_stage_number,
                f"TimeLog row {row + 1}, column 12 (stage number)",
            )
            well_text = self._safe_text(well_name)
            unfinished_stage = (
                well_text in wells_with_completion_markers
                and stage_number is not None
                and stage_number > 0
                and (well_text, stage_number) not in completed_stage_keys
            )
            duration = (
                None
                if unfinished_stage and self._is_blank(raw_duration)
                else self._safe_float(
                    raw_duration,
                    f"TimeLog row {row + 1}, column 19 (duration)",
                )
            )

            if not self._is_blank(date_time):
                from logic.calc_time import parse_datetime

                if parse_datetime(date_time) is None:
                    message = (
                        f"Invalid timestamp at TimeLog row {row + 1}, "
                        f"column 18: {date_time!r}."
                    )
                    self.warnings.append(message)
                    self._add_diagnostic(
                        "TimeLog",
                        f"R{row + 1}",
                        "The TimeLog timestamp is not in a recognized date/time format.",
                        "Correct the timestamp using the workbook's established date/time format; the row was retained but cannot contribute to completion-cycle estimates.",
                        severity="data_error",
                        affected_data="timestamp remains in source data but is unusable for cycle calculations",
                    )

            if not self._is_blank(well_name):
                list_wells = set(self._list_wells())
                well_text = self._safe_text(well_name)
                if list_wells and well_text not in list_wells:
                    self._add_diagnostic(
                        "TimeLog",
                        f"K{row + 1}",
                        f"Time-log well {well_text!r} is not present in the TMT List.",
                        "Correct the well identifier; this row remains available but is unassociated.",
                        severity="data_error",
                        affected_data="the time-log row was retained but does not contribute to well-specific completion data",
                    )

            rows.append({
                "source_row": row + 1,
                "well_name": self._safe_text(well_name),
                "stage_number": stage_number,
                "attempt": attempt,
                "party": self._safe_text(party),
                "main_event": self._safe_text(main_event),
                "time_type": self._safe_text(time_type),
                "complete": self._safe_text(complete),
                "date_time": date_time,
                "start_time": date_time,
                "duration": duration,
            })
            row += 1

        return {"rows": rows}

    def parse_all(self) -> Dict[str, Any]:
        self.warnings = []
        self.diagnostics = []
        missing_sheets = self.validate_required_sheets()
        for sheet_name in missing_sheets:
            self.warnings.append(f"Missing required worksheet: {sheet_name}")
            self.diagnostics.append(
                ExtractionDiagnostic(
                    severity="data_error",
                    message=f"Required worksheet {sheet_name} was not found.",
                    action="Restore the worksheet from the source workbook template.",
                    can_continue=True,
                    affected_data="fields from this worksheet are unavailable",
                    file=self.file_path,
                    worksheet=sheet_name,
                )
            )
        empty_list = {
            "customer": None,
            "pad_name": None,
            "wells": [],
            "well_details": [],
            "well_count": 0,
            "stages_per_well": {},
            "total_stages": 0.0,
        }
        empty_chemicals = {"chemical_count": 0, "chemicals": []}
        empty_sandbol = {
            "sand_on_location": None,
            "records": [],
            "raw_loads": [],
            "cleaned_loads": [],
            "cleaned_load_count": 0,
            "warnings": [],
        }
        empty_completed = {
            "completed_by_well": {},
            "total_completed_stages": None,
        }
        empty_sand_data = {
            "total_design": None,
            "actual_pumped_total": None,
            "stage_rows": [],
        }

        return {
            "list_tab": self.parse_list_tab() if "List" in self.sheets else empty_list,
            "chemdispatch_tab": (
                self.parse_chemdispatch_tab()
                if "ChemDispatch" in self.sheets
                else empty_chemicals
            ),
            "sandbol_tab": (
                self.parse_sandbol_tab() if "SandBOL" in self.sheets else empty_sandbol
            ),
            "sandinfo_completed": (
                self.parse_sandinfo_completed_stages()
                if "SandInfo" in self.sheets
                else empty_completed
            ),
            "sandinfo_stage_data": (
                self.parse_sandinfo_stage_data()
                if "SandInfo" in self.sheets
                else empty_sand_data
            ),
            "timelog_data": (
                self.parse_timelog_data()
                if "TimeLog" in self.sheets
                else {"rows": []}
            ),
            "warnings": self.validate_required_columns() + self.warnings,
            "diagnostics": [diagnostic.to_dict() for diagnostic in self.diagnostics],
        }

    def _cell(self, df: pd.DataFrame, row: int, col: int) -> Any:
        try:
            return df.iat[row, col]
        except (IndexError, KeyError):
            return None

    def _list_wells(self) -> List[str]:
        df = self.sheets.get("List")
        if df is None:
            return []

        wells = []
        row = 2
        while row < len(df):
            value = self._cell(df, row, 3)
            if self._is_blank(value):
                break
            wells.append(str(value).strip())
            row += 1
        return wells

    def _is_blank(self, value: Any) -> bool:
        if value is None:
            return True
        try:
            if pd.isna(value):
                return True
        except (TypeError, ValueError):
            pass
        return str(value).strip() == ""

    def _safe_text(self, value: Any) -> str:
        if self._is_blank(value):
            return ""
        return str(value).strip()

    def _safe_sum(self, values: List[Any]) -> Optional[float]:
        parsed = [self._safe_float(value) for value in values]
        if any(value is None for value in parsed):
            return None
        return sum(parsed)

    def _safe_float(self, value: Any, context: str = "") -> Optional[float]:
        try:
            if value is None or pd.isna(value):
                if context:
                    self._missing_numeric(context)
                return None
            text = str(value).replace(",", "").strip()
            if text == "":
                if context:
                    self._missing_numeric(context)
                return None
            number = float(text)
            if pd.isna(number) or number in (float("inf"), float("-inf")):
                raise ValueError
            return number
        except (TypeError, ValueError):
            if context:
                message = f"Invalid numeric value at {context}: {value!r}."
                self.warnings.append(message)
                sheet_name, cell = self._parse_context(context)
                self.diagnostics.append(
                    ExtractionDiagnostic(
                        severity="data_error",
                        message="An expected numeric value is invalid.",
                        action="Check the source cell and enter a valid number.",
                        can_continue=True,
                        affected_data="this value was left missing",
                        file=self.file_path,
                        worksheet=sheet_name,
                        cell=cell,
                    )
                )
            return None

    def _missing_numeric(self, context: str) -> None:
        sheet_name, cell = self._parse_context(context)
        value_label = context.rsplit("(", 1)[-1].rstrip(")")
        self._add_diagnostic(
            sheet_name or "TMT",
            cell,
            f"Expected numeric value for {value_label} is blank.",
            "Confirm that the cell may be blank or enter the measured value.",
            severity="warning",
            affected_data="this value remains missing and was not treated as zero",
        )

    def _parse_context(self, context: str) -> tuple[Optional[str], Optional[str]]:
        try:
            sheet_name, location = context.split(" row ", 1)
            row_text, column_text = location.split(", column ", 1)
            column_number = int(column_text.split(" ", 1)[0])
            return sheet_name, f"{self._excel_column(column_number)}{int(row_text)}"
        except (ValueError, IndexError):
            return None, None

    def _add_diagnostic(
        self,
        sheet_name: str,
        cell: Optional[str],
        message: str,
        action: str,
        *,
        severity: str = "warning",
        affected_data: str = "may be incomplete",
    ) -> None:
        self.diagnostics.append(
            ExtractionDiagnostic(
                severity=severity,
                message=message,
                action=action,
                can_continue=True,
                affected_data=affected_data,
                file=self.file_path,
                worksheet=sheet_name,
                cell=cell,
            )
        )

    @staticmethod
    def _excel_column(number: int) -> str:
        letters = ""
        while number:
            number, remainder = divmod(number - 1, 26)
            letters = chr(65 + remainder) + letters
        return letters

    @staticmethod
    def _column_number(column: str) -> int:
        result = 0
        for character in column:
            result = result * 26 + ord(character.upper()) - 64
        return result

    def _normalize_label(self, value: Any) -> str:
        if self._is_blank(value):
            return ""
        return "".join(character.lower() for character in str(value) if character.isalnum())
