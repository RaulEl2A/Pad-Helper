from pathlib import Path
from typing import Any, Dict, List, Optional

import pandas as pd

from logic.diagnostics import ExtractionDiagnostic


class TSParser:
    def __init__(
        self,
        workbook_sheets: Dict[str, pd.DataFrame],
        file_path: str = "",
    ) -> None:
        self.sheets = workbook_sheets
        self.file_path = file_path
        self.numeric_warnings: List[str] = []
        self.diagnostics: List[ExtractionDiagnostic] = []

    def parse_info_tab(self) -> Dict[str, Any]:
        if "Info" not in self.sheets:
            self._add_diagnostic(
                "Info",
                None,
                "The Info worksheet was not found.",
                "Add the Info worksheet or verify the source workbook.",
                severity="data_error",
                affected_data="the four requested Info cells are unavailable",
            )
            return {"cells": {address: None for address in ("D22", "D23", "D31", "D35")}}

        df = self.sheets["Info"]
        addresses = {"D22": (21, 3), "D23": (22, 3), "D31": (30, 3), "D35": (34, 3)}
        values = {}
        for address, (row, column) in addresses.items():
            value = self._cell(df, row, column)
            values[address] = value
            if self._is_blank(value):
                self._add_diagnostic(
                    "Info",
                    address,
                    f"Required source cell {address} is blank or outside the worksheet bounds.",
                    "Check the Tech Sheet Info layout and fill the source value if required.",
                    severity="warning",
                    affected_data="this Info value remains missing",
                )
        return {"cells": values}

    def parse_database_tab(self) -> Dict[str, Any]:
        stage_columns = ("S", "T")
        geometry_columns = ("BQ", "BR", "BS", "BT")
        chemical_columns = [
            self._excel_column(index)
            for index in range(self._column_number("EJ"), self._column_number("FC") + 1)
        ]
        design_columns = [
            self._excel_column(index)
            for index in range(self._column_number("AI"), self._column_number("BB") + 1)
        ]
        column_pairs = list(zip(design_columns, chemical_columns))

        if "Database" not in self.sheets:
            self._add_diagnostic(
                "Database",
                None,
                "The Database worksheet was not found.",
                "Add the Database worksheet or verify the source workbook.",
                severity="data_error",
                affected_data="stage, geometry, and actual-usage source ranges are unavailable",
            )
            return {
                "rows": [],
                "design_rows": [],
                "chemical_column_pairs": [
                    {"design_column": design, "database_column": actual}
                    for design, actual in column_pairs
                ],
            }

        if "Design" not in self.sheets:
            self._add_diagnostic(
                "Design",
                None,
                "The Design worksheet was not found.",
                "Add the Design worksheet or verify the source workbook.",
                severity="data_error",
                affected_data="design-range values are unavailable",
            )

        df = self.sheets["Database"]
        rows = []
        for row in range(5, len(df)):
            stage_values = {
                column: self._cell(df, row, self._column_number(column) - 1)
                for column in stage_columns
            }
            geometry_values = {
                column: self._cell(df, row, self._column_number(column) - 1)
                for column in geometry_columns
            }
            raw_actual_values = {
                column: self._cell(df, row, self._column_number(column) - 1)
                for column in chemical_columns
            }
            actual_values = {}
            invalid_actual_values = {}
            for column, value in raw_actual_values.items():
                if self._is_blank(value):
                    actual_values[column] = None
                    continue
                parsed_value = self._safe_float(
                    value,
                    f"Database row {row + 1}, column {self._column_number(column)} (actual chemical usage)",
                )
                actual_values[column] = parsed_value
                if parsed_value is None:
                    invalid_actual_values[column] = value
            missing_actual_columns = [
                column
                for column, value in raw_actual_values.items()
                if self._is_blank(value)
            ]
            if missing_actual_columns and any(
                not self._is_blank(value) for value in stage_values.values()
            ):
                self._add_diagnostic(
                    "Database",
                    f"EJ{row + 1}:FC{row + 1}",
                    "Some actual chemical usage cells are blank; the stage completion rule could not be verified from the supplied source mapping.",
                    "Confirm the stage status and apply the documented blank-as-zero convention only to completed stages.",
                    severity="warning",
                    affected_data="blank usage values remain null and were not treated as zero",
                )
            if any(
                not self._is_blank(value)
                for mapping in (
                    stage_values,
                    geometry_values,
                    raw_actual_values,
                )
                for value in mapping.values()
            ):
                rows.append(
                    {
                        "source_row": row + 1,
                        "stage_record": stage_values,
                        "completion_and_geometry_source_values": geometry_values,
                        "actual_chemical_values": actual_values,
                        "invalid_actual_chemical_values": invalid_actual_values,
                    }
                )

        design_rows = self._extract_range_rows("Design", design_columns, 0)
        return {
            "rows": rows,
            "design_rows": design_rows,
            "chemical_column_pairs": [
                {"design_column": design, "database_column": actual}
                for design, actual in column_pairs
            ],
        }

    def _extract_range_rows(
        self,
        sheet_name: str,
        columns: List[str],
        first_row_index: int,
    ) -> List[Dict[str, Any]]:
        df = self.sheets.get(sheet_name)
        if df is None:
            return []
        rows = []
        for row in range(first_row_index, len(df)):
            values = {
                column: self._cell(df, row, self._column_number(column) - 1)
                for column in columns
            }
            if any(not self._is_blank(value) for value in values.values()):
                rows.append({"source_row": row + 1, "values": values})
        return rows

    def parse_wellbore_tab(self) -> Dict[str, Any]:
        if "Wellbore" not in self.sheets:
            return {"pipe_sections": [], "survey_rows": []}

        df = self.sheets["Wellbore"]
        pipe_sections: List[Dict[str, Any]] = []
        row = 13

        while row < len(df):
            pipe_type = self._cell(df, row, 2)
            top_depth = self._cell(df, row, 3)
            bottom_depth = self._cell(df, row, 4)
            capacity_factor = self._cell(df, row, 5)

            if self._is_blank(pipe_type):
                break

            pipe_sections.append({
                "pipe_type": str(pipe_type).strip(),
                "top_depth": self._safe_float(
                    top_depth, f"Wellbore row {row + 1}, column 4 (top depth)"
                ),
                "bottom_depth": self._safe_float(
                    bottom_depth, f"Wellbore row {row + 1}, column 5 (bottom depth)"
                ),
                "capacity_factor": self._safe_float(
                    capacity_factor,
                    f"Wellbore row {row + 1}, column 6 (capacity factor)",
                ),
            })
            row += 1

        survey_rows: List[Dict[str, Any]] = []
        row = 32

        while row < len(df):
            md = self._cell(df, row, 1)
            inc = self._cell(df, row, 2)
            azm = self._cell(df, row, 3)

            if self._is_blank(md):
                break

            survey_rows.append({
                "measured_depth": self._safe_float(
                    md, f"Wellbore row {row + 1}, column 2 (measured depth)"
                ),
                "inclination": self._safe_float(
                    inc, f"Wellbore row {row + 1}, column 3 (inclination)"
                ),
                "azimuth": self._safe_float(
                    azm, f"Wellbore row {row + 1}, column 4 (azimuth)"
                ),
            })
            row += 1

        return {"pipe_sections": pipe_sections, "survey_rows": survey_rows}

    def parse_chem_tab(self) -> Dict[str, Any]:
        if "Chem" not in self.sheets:
            self._add_diagnostic(
                "Chem",
                None,
                "The Chem worksheet was not found.",
                "Add the Chem worksheet or verify the source workbook.",
                severity="data_error",
                affected_data="Tech Sheet chemical stage usage is unavailable",
            )
            return {
                "chemical_names": [],
                "chemical_columns": {},
                "stage_strap_rows": [],
                "usage_by_stage": {},
                "stage_count": 0,
                "chemical_count": 0,
                "warnings": ["Chem sheet was not loaded."] + self.numeric_warnings,
            }

        df = self.sheets["Chem"]
        header_row = 4
        stage_col = 1
        category_col = 3
        first_chemical_col = 4  # E (zero-based)
        end_chemical_col = 24  # X inclusive, exclusive Python range end

        chemical_columns: Dict[int, str] = {}
        for col in range(first_chemical_col, min(end_chemical_col, len(df.columns))):
            header = self._cell(df, header_row, col)
            if self._is_blank(header):
                continue
            header_text = str(header).strip()
            # Unused chemical slots may have a numeric zero or a zero string.
            if header_text in {"0", "0.0"} or (isinstance(header, (int, float)) and header == 0):
                continue
            if self._is_nonchemical_header(header_text):
                continue
            chemical_columns[col] = header_text

        chemical_names = list(chemical_columns.values())
        stage_strap_rows: List[Dict[str, Any]] = []
        usage_by_stage: Dict[str, Dict[str, Optional[float]]] = {}
        warnings: List[str] = []
        current_stage: Any = None
        skipped_future_rows = 0

        for row in range(header_row + 1, len(df)):
            stage_value = self._cell(df, row, stage_col)
            category_value = self._cell(df, row, category_col)

            # Summary labels are not stage numbers or StageStrap records.
            if self._normalize_text(stage_value) in {"total", "totals"}:
                current_stage = None
                continue

            if not self._is_blank(stage_value):
                parsed_stage = self._parse_stage_number(stage_value)
                if parsed_stage is not None:
                    current_stage = parsed_stage
                else:
                    current_stage = None
                    message = (
                        f"Invalid stage number on Chem row {row + 1}: "
                        f"{stage_value!r}."
                    )
                    warnings.append(message)
                    self._add_diagnostic(
                        "Chem",
                        f"B{row + 1}",
                        "A stage number is invalid, so this StageStrap row cannot be associated safely.",
                        "Correct the stage value in column B; this row was skipped.",
                        severity="data_error",
                        affected_data="StageStrap usage on this row was skipped",
                    )

            if self._normalize_text(category_value) != "stagestrap":
                continue

            if current_stage is None:
                warnings.append(
                    f"StageStrap found on Excel row {row + 1} without a stage number."
                )
                self._add_diagnostic(
                    "Chem",
                    f"D{row + 1}",
                    "A StageStrap row has no valid stage association.",
                    "Correct the stage cell in column B; this row was skipped.",
                    severity="data_error",
                    affected_data="StageStrap usage on this row was skipped",
                )
                continue

            usage: Dict[str, Optional[float]] = {}
            for col, chemical_name in chemical_columns.items():
                usage[chemical_name] = self._safe_float(
                    self._cell(df, row, col),
                    f"Chem row {row + 1}, column {col + 1} ({chemical_name})",
                )

            # Future/unpumped stage templates have an all-zero StageStrap row.
            # Keep a completed stage when one chemical is zero but another is
            # positive. Skip only when every chemical value is zero.
            has_positive_usage = any(
                value is not None and value > 0 for value in usage.values()
            )
            has_missing_usage = any(value is None for value in usage.values())
            if not has_positive_usage and not has_missing_usage:
                skipped_future_rows += 1
                continue

            stage_key = self._stage_key(current_stage)
            stage_record = {
                "stage_number": current_stage,
                "excel_row": row + 1,
                "usage": usage,
                "has_stage_activity": True if has_positive_usage else None,
            }
            stage_strap_rows.append(stage_record)

            if stage_key in usage_by_stage:
                warnings.append(
                    f"Stage {stage_key} has more than one active StageStrap row. "
                    "The last row was retained in usage_by_stage."
                )
                self._add_diagnostic(
                    "Chem",
                    f"D{row + 1}",
                    f"Stage {stage_key} has more than one active StageStrap row.",
                    "Review duplicate rows; all source rows are retained, and the last row is used in the stage index.",
                    severity="warning",
                    affected_data="duplicate stage records remain available for review",
                )
            usage_by_stage[stage_key] = usage

        return {
            "chemical_names": chemical_names,
            "chemical_columns": {
                chemical_name: col + 1
                for col, chemical_name in chemical_columns.items()
            },
            "stage_strap_rows": stage_strap_rows,
            "usage_by_stage": usage_by_stage,
            "stage_count": len(stage_strap_rows),
            "chemical_count": len(chemical_names),
            "skipped_future_stage_rows": skipped_future_rows,
            "warnings": warnings + self.numeric_warnings,
        }

    def parse_all(self) -> Dict[str, Any]:
        self.numeric_warnings = []
        self.diagnostics = []
        info_data = self.parse_info_tab()
        database_data = self.parse_database_tab()
        wellbore_data = self.parse_wellbore_tab()
        chem_data = self.parse_chem_tab()
        warnings = list(chem_data.get("warnings", []))
        if "Wellbore" not in self.sheets:
            warnings.append("Wellbore sheet was not loaded.")
            self._add_diagnostic(
                "Wellbore",
                None,
                "The Wellbore worksheet was not found.",
                "Add the Wellbore worksheet or verify the source workbook.",
                severity="data_error",
                affected_data="pipe and survey calculations are unavailable",
            )
        else:
            column_count = len(self.sheets["Wellbore"].columns)
            if column_count < 6:
                warnings.append(
                    f"Wellbore has {column_count} columns; "
                    "the parser reads through column 6."
                )
                self._add_diagnostic(
                    "Wellbore",
                    None,
                    f"The worksheet has {column_count} columns; six are required by the current parser.",
                    "Restore the expected worksheet columns.",
                    severity="data_error",
                    affected_data="pipe-section values beyond available columns are missing",
                )
        if "Chem" in self.sheets and len(self.sheets["Chem"].columns) < 5:
            warnings.append(
                f"Chem has {len(self.sheets['Chem'].columns)} columns; "
                "the parser reads through column 5."
            )
            self._add_diagnostic(
                "Chem",
                None,
                "The worksheet has fewer than five columns required by the current parser.",
                "Restore the expected worksheet columns.",
                severity="data_error",
                affected_data="chemical stage usage may be incomplete",
            )
        required_widths = {"Info": 4, "Design": 54, "Database": 159}
        for sheet_name, minimum in required_widths.items():
            frame = self.sheets.get(sheet_name)
            if frame is not None and len(frame.columns) < minimum:
                warnings.append(
                    f"{sheet_name} has {len(frame.columns)} columns; the requested mapping reads through column {minimum}."
                )
                self._add_diagnostic(
                    sheet_name,
                    None,
                    f"The worksheet has {len(frame.columns)} columns; column {minimum} is required by the requested mapping.",
                    "Restore the expected worksheet columns and retry.",
                    severity="data_error",
                    affected_data="cells beyond the available columns were left missing",
                )

        return {
            "info_tab": info_data,
            "database_tab": database_data,
            "wellbore_tab": wellbore_data,
            "chem_tab": chem_data,
            "warnings": warnings,
            "diagnostics": [diagnostic.to_dict() for diagnostic in self.diagnostics],
            "source_file": str(Path(self.file_path).name) if self.file_path else "",
        }

    def _cell(self, df: pd.DataFrame, row: int, col: int) -> Any:
        try:
            return df.iat[row, col]
        except (IndexError, KeyError):
            return None

    def _is_blank(self, value: Any) -> bool:
        if value is None:
            return True
        try:
            if pd.isna(value):
                return True
        except (TypeError, ValueError):
            pass
        return str(value).strip() == ""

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
                self.numeric_warnings.append(message)
                sheet_name, cell = self._parse_context(context)
                self._add_diagnostic(
                    sheet_name or "Tech Sheet",
                    cell,
                    "An expected numeric value is invalid.",
                    "Check the source cell and enter a valid number.",
                    severity="data_error",
                    affected_data="this value was left missing",
                )
            return None

    def _missing_numeric(self, context: str) -> None:
        sheet_name, cell = self._parse_context(context)
        value_label = context.rsplit("(", 1)[-1].rstrip(")")
        self.numeric_warnings.append(
            f"Missing numeric value at {context}; the value was left null."
        )
        self._add_diagnostic(
            sheet_name or "Tech Sheet",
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
                file=Path(self.file_path).name if self.file_path else None,
                worksheet=sheet_name,
                cell=cell,
            )
        )

    @staticmethod
    def _column_number(column: str) -> int:
        result = 0
        for character in column:
            result = result * 26 + ord(character.upper()) - 64
        return result

    @staticmethod
    def _excel_column(number: int) -> str:
        letters = ""
        while number:
            number, remainder = divmod(number - 1, 26)
            letters = chr(65 + remainder) + letters
        return letters

    def _parse_stage_number(self, value: Any) -> Any:
        if self._is_blank(value):
            return None
        try:
            number = float(str(value).replace(",", "").strip())
            return int(number) if number.is_integer() else number
        except (TypeError, ValueError):
            return None

    def _stage_key(self, value: Any) -> str:
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value).strip()

    def _normalize_text(self, value: Any) -> str:
        if self._is_blank(value):
            return ""
        return "".join(str(value).strip().lower().split())

    def _is_nonchemical_header(self, header: str) -> bool:
        return self._normalize_text(header) in {
            "stage#", "stage", "category", "well", "wellname"
        }
