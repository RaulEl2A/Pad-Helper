import os
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from logic.diagnostics import ExtractionDiagnostic
from logic.excel_loader import ExcelLoader
from logic.parser_ttmt import TTMTParser
from logic.parser_ts import TSParser
from logic.extraction_service import matching_wells
from logic.pad_data_json import (
    adapt_pad_data_document,
    build_pad_data_document,
    load_pad_data_file,
    save_pad_data_file,
)
from models.app_state import AppState
from ui.tab_chemical import ChemicalTab
from ui.tab_final_sand import FinalSandTab
from ui.tab_time import TimeTab
from ui.tab_wellbore import WellboreTab
from ui.diagnostic_dialogs import show_error_dialog


class PadHelperApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Frac Calculator")
        self.root.geometry("1400x850")
        self.root.minsize(1100, 700)
        self._maximize_window()

        self.state = AppState()
        self.loader = ExcelLoader()

        self._build_top_bar()
        self._build_notebook()

    def _maximize_window(self) -> None:
        try:
            self.root.state("zoomed")
        except Exception:
            try:
                self.root.attributes("-zoomed", True)
            except Exception:
                pass

    def _build_top_bar(self) -> None:
        top_frame = ttk.Frame(self.root, padding=10)
        top_frame.pack(side="top", fill="x")

        self.btn_load_ttmt = ttk.Button(
            top_frame,
            text="Load TT and MT",
            command=self.load_ttmt_file,
        )
        self.btn_load_ttmt.grid(
            row=0,
            column=0,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.btn_load_ts = ttk.Button(
            top_frame,
            text="Load TS Files",
            command=self.load_ts_files,
        )
        self.btn_load_ts.grid(
            row=0,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.btn_load_json = ttk.Button(
            top_frame,
            text="Load Extracted JSON",
            command=self.load_json_file,
        )
        self.btn_load_json.grid(
            row=1,
            column=4,
            padx=5,
            pady=5,
            sticky="w",
        )

        self.btn_export_json = ttk.Button(
            top_frame,
            text="Export Extracted JSON",
            command=self.export_json_file,
        )
        self.btn_export_json.grid(
            row=1,
            column=5,
            padx=5,
            pady=5,
            sticky="w",
        )

        ttk.Label(top_frame, text="TT and MT File:").grid(
            row=0,
            column=2,
            padx=(20, 5),
            pady=5,
            sticky="e",
        )
        self.lbl_ttmt_file = ttk.Label(
            top_frame,
            text="None loaded",
            width=60,
        )
        self.lbl_ttmt_file.grid(
            row=0,
            column=3,
            padx=5,
            pady=5,
            sticky="w",
        )

        ttk.Label(top_frame, text="Matched TS Files:").grid(
            row=1,
            column=0,
            padx=5,
            pady=5,
            sticky="e",
        )
        self.lbl_matched_ts = ttk.Label(
            top_frame,
            text="0",
            width=20,
        )
        self.lbl_matched_ts.grid(
            row=1,
            column=1,
            padx=5,
            pady=5,
            sticky="w",
        )

        ttk.Label(top_frame, text="Unmatched TS Files:").grid(
            row=1,
            column=2,
            padx=5,
            pady=5,
            sticky="e",
        )
        self.lbl_unmatched_ts = ttk.Label(
            top_frame,
            text="0",
            width=20,
        )
        self.lbl_unmatched_ts.grid(
            row=1,
            column=3,
            padx=5,
            pady=5,
            sticky="w",
        )

        ttk.Label(top_frame, text="Status:").grid(
            row=2,
            column=0,
            padx=5,
            pady=5,
            sticky="e",
        )
        self.lbl_status = ttk.Label(
            top_frame,
            text="Ready",
            width=100,
        )
        self.lbl_status.grid(
            row=2,
            column=1,
            columnspan=3,
            padx=5,
            pady=5,
            sticky="w",
        )

    def _build_notebook(self) -> None:
        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(
            fill="both",
            expand=True,
            padx=10,
            pady=(0, 10),
        )

        self.chemical_tab = ChemicalTab(self.notebook)
        self.time_tab = TimeTab(self.notebook)
        self.final_sand_tab = FinalSandTab(self.notebook)
        self.wellbore_tab = WellboreTab(self.notebook)

        self.notebook.add(self.chemical_tab.frame, text="Chemical")
        self.notebook.add(self.time_tab.frame, text="Time")
        self.notebook.add(self.final_sand_tab.frame, text="Final Sand")
        self.notebook.add(self.wellbore_tab.frame, text="Wellbore")

    def load_ttmt_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Select TT and MT File",
            filetypes=[("Excel Files", "*.xlsx *.xlsm *.xls")],
        )

        if not file_path:
            return

        try:
            self.loader.set_ttmt_file(file_path)

            required_sheets = [
                "List",
                "ChemDispatch",
                "SetUp",
                "SandBOL",
                "SandInfo",
                "strapCharts",
                "TimeLog",
            ]

            workbook_sheets = self.loader.read_multiple_sheets(
                file_path,
                required_sheets,
            )

            parser = TTMTParser(workbook_sheets, file_path)
            parsed_data = parser.parse_all()
            if parsed_data.get("warnings"):
                diagnostics = [
                    ExtractionDiagnostic.from_dict(item).operator_message()
                    for item in parsed_data.get("diagnostics", [])
                ]
                messagebox.showwarning(
                    "TMT Extraction Warnings",
                    "Review the TMT extraction warnings:\n\n"
                    + "\n".join(
                        (diagnostics or parsed_data["warnings"])[:20]
                    ),
                )

            self.state.ttmt_file_path = file_path
            self.state.ttmt_data = parsed_data
            self.state.source_metadata = {
                "tmt_file": os.path.basename(file_path),
                "tech_sheets": [],
            }
            self.state.diagnostics = []
            self.state.source_manifest = {}
            self.state.ts_file_paths = []
            self.state.matched_ts_files = []
            self.state.unmatched_ts_files = []
            self.state.ts_data = {}
            self._add_missing_ts_diagnostics(
                parsed_data.get("list_tab", {}).get("wells", []),
                self.state.ts_data,
            )

            self.lbl_ttmt_file.config(
                text=os.path.basename(file_path)
            )
            self.lbl_matched_ts.config(text="0")
            self.lbl_unmatched_ts.config(text="0")
            self.lbl_status.config(
                text=self._pad_load_summary()
            )

            self.refresh_tabs()

            messagebox.showinfo(
                "Success",
                "TT and MT file loaded and parsed successfully.",
            )

        except Exception as exc:
            show_error_dialog(
                self.root,
                "TMT Load Error",
                "The TMT workbook could not be processed. Check that the file is a valid Excel workbook with the expected worksheets.",
                exc,
            )
            self.lbl_status.config(
                text="Failed to load TT and MT file."
            )

    def load_ts_files(self) -> None:
        file_paths = filedialog.askopenfilenames(
            title="Select TS Files",
            filetypes=[("Excel Files", "*.xlsx *.xlsm *.xls")],
        )

        if not file_paths:
            return

        if not self.state.ttmt_file_path:
            messagebox.showwarning(
                "No TT and MT File",
                "Please load the TT and MT file first.",
            )
            return

        try:
            self.loader.set_ts_files(list(file_paths))

            ttmt_wells = self.state.ttmt_data.get(
                "list_tab",
                {},
            ).get("wells", [])

            matched = []
            unmatched = []
            ts_data = {}
            chem_stage_count = 0
            chem_name_count = 0
            chem_warnings = []
            association_warnings = []

            for file_path in file_paths:
                base_name = os.path.basename(file_path).lower()
                candidate_wells = self._matching_ts_wells(
                    base_name,
                    ttmt_wells,
                )

                if not candidate_wells:
                    unmatched.append(file_path)
                    continue

                if len(candidate_wells) > 1:
                    unmatched.append(file_path)
                    warning = (
                        f"{os.path.basename(file_path)}: ambiguous Tech Sheet "
                        "match for wells "
                        + ", ".join(candidate_wells)
                        + "; this file was not loaded."
                    )
                    chem_warnings.append(warning)
                    association_warnings.append(warning)
                    continue

                matched_well = candidate_wells[0]

                if matched_well in ts_data:
                    unmatched.append(file_path)
                    warning = (
                        f"{os.path.basename(file_path)}: multiple Tech Sheets "
                        f"matched {matched_well}; this duplicate was not loaded."
                    )
                    chem_warnings.append(warning)
                    association_warnings.append(warning)
                    continue

                matched.append(file_path)

                workbook_sheets = self.loader.read_multiple_sheets(
                    file_path,
                    ["Info", "Wellbore", "Chem", "Design", "Database"],
                )

                parser = TSParser(workbook_sheets, file_path)
                parsed_ts_data = parser.parse_all()
                wellbore_data = parsed_ts_data["wellbore_tab"]
                chem_data = parsed_ts_data["chem_tab"]

                # Preserve the prior top-level Wellbore structure so the
                # existing Wellbore tab continues to work. Add Chem data
                # alongside those existing fields.
                combined_data = dict(wellbore_data)
                combined_data["chem_tab"] = chem_data
                combined_data["info_tab"] = parsed_ts_data.get("info_tab", {})
                combined_data["database_tab"] = parsed_ts_data.get("database_tab", {})
                combined_data["source_file"] = os.path.basename(file_path)
                combined_data["warnings"] = parsed_ts_data.get("warnings", [])
                combined_data["diagnostics"] = parsed_ts_data.get("diagnostics", [])

                ts_data[matched_well] = combined_data
                for warning in parsed_ts_data.get("warnings", []):
                    chem_warnings.append(
                        f"{os.path.basename(file_path)}: {warning}"
                    )

                chem_stage_count += chem_data.get("stage_count", 0)
                chem_name_count = max(
                    chem_name_count,
                    chem_data.get("chemical_count", 0),
                )

            self.state.ts_file_paths = list(file_paths)
            self.state.matched_ts_files = matched
            self.state.unmatched_ts_files = unmatched
            self.state.ts_data = ts_data
            self.state.source_metadata["tech_sheets"] = [
                {
                    "well_name": well_name,
                    "file": data.get("source_file", ""),
                }
                for well_name, data in ts_data.items()
            ]
            self.state.diagnostics = association_warnings
            self._add_missing_ts_diagnostics(ttmt_wells, ts_data)

            self.lbl_matched_ts.config(text=str(len(matched)))
            self.lbl_unmatched_ts.config(text=str(len(unmatched)))
            self.lbl_status.config(
                text=self._pad_load_summary()
            )

            if unmatched:
                unmatched_names = [
                    os.path.basename(path)
                    for path in unmatched
                ]
                messagebox.showwarning(
                    "Unmatched TS Files",
                    "These TS files did not match TT and MT wells:\n\n"
                    + "\n".join(unmatched_names),
                )

            if chem_warnings:
                operator_messages = [
                    ExtractionDiagnostic.from_dict(item).operator_message()
                    for data in ts_data.values()
                    for item in data.get("diagnostics", [])
                ]
                operator_messages.extend(
                    ExtractionDiagnostic(
                        severity="warning",
                        message=str(item),
                        action="Review the Tech Sheet filename and well association.",
                        can_continue=True,
                        affected_data="the unmatched or duplicate file was skipped",
                    ).operator_message()
                    for item in association_warnings
                )
                messagebox.showwarning(
                    "Tech Sheet Warnings",
                    "\n\n".join(
                        (operator_messages or chem_warnings)[:20]
                    ),
                )

            self.refresh_tabs()

        except Exception as exc:
            show_error_dialog(
                self.root,
                "Tech Sheet Load Error",
                "One or more Tech Sheet workbooks could not be processed. Check that the selected files are valid and use the expected worksheet layout.",
                exc,
            )
            self.lbl_status.config(text="Failed to load TS files.")

    def _matching_ts_wells(
        self,
        base_name: str,
        ttmt_wells,
    ) -> list[str]:
        return matching_wells(base_name, ttmt_wells)

    def refresh_tabs(self) -> None:
        self.chemical_tab.update_from_state(self.state)
        self.time_tab.update_from_state(self.state)
        self.final_sand_tab.update_from_state(self.state)
        self.wellbore_tab.update_from_state(self.state)

    def _add_missing_ts_diagnostics(self, wells, ts_data) -> None:
        present = {
            item.get("message")
            for item in self.state.diagnostics
            if isinstance(item, dict)
        }
        for well_name in wells:
            if well_name in ts_data:
                continue
            message = f"Tech Sheet not found for {well_name}."
            if message not in present:
                self.state.diagnostics.append(
                    ExtractionDiagnostic(
                        severity="warning",
                        message=message,
                        action="Select the Tech Sheet workbook for this well when available.",
                        can_continue=True,
                        affected_data="TMT data was loaded; Tech Sheet-dependent calculations may be unavailable",
                    ).to_dict()
                )

    def _pad_load_summary(self) -> str:
        if not self.state.ttmt_data:
            return "Ready"
        list_tab = self.state.ttmt_data.get("list_tab", {})
        wells = list_tab.get("wells", [])
        missing_ts = sum(1 for well in wells if well not in self.state.ts_data)
        diagnostics = []
        tmt_data = self.state.ttmt_data
        tmt_diagnostics = tmt_data.get("diagnostics", []) or []
        if tmt_diagnostics:
            diagnostics.extend(tmt_diagnostics)
        else:
            diagnostics.extend(
                {"severity": "warning", "message": warning}
                for warning in tmt_data.get("warnings", []) or []
            )
        diagnostics.extend(
            item if isinstance(item, dict) else {"severity": "warning", "message": str(item)}
            for item in self.state.diagnostics
        )
        for data in self.state.ts_data.values():
            if data.get("diagnostics"):
                diagnostics.extend(data["diagnostics"])
            else:
                diagnostics.extend(
                    {"severity": "warning", "message": warning}
                    for warning in data.get("warnings", []) or []
                )
        unique = {
            (
                item.get("severity", "warning"),
                item.get("message", ""),
                item.get("file", ""),
                item.get("worksheet", ""),
                item.get("cell", ""),
            )
            for item in diagnostics
        }
        warning_count = sum(item[0] == "warning" for item in unique)
        data_error_count = sum(item[0] == "data_error" for item in unique)
        pad_name = list_tab.get("pad_name") or "Unknown pad"
        return (
            f"Pad loaded: {pad_name} | {len(wells)} wells | "
            f"{missing_ts} missing Tech Sheets | {warning_count} warnings | "
            f"{data_error_count} data errors"
        )

    def export_json_file(self) -> None:
        if not self.state.ttmt_data:
            messagebox.showwarning(
                "No Extracted Data",
                "Load a TMT workbook or extracted JSON before exporting.",
            )
            return

        file_path = filedialog.asksaveasfilename(
            title="Export Pad Helper Data",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")],
        )
        if not file_path:
            return

        try:
            document = build_pad_data_document(
                self.state.ttmt_data,
                self.state.ts_data,
                self.state.source_metadata,
                self.state.diagnostics,
            )
            if self.state.source_manifest:
                document["source_manifest"] = self.state.source_manifest
            save_pad_data_file(file_path, document)
            self.lbl_status.config(
                text=f"Extracted data exported to {os.path.basename(file_path)}."
            )
            messagebox.showinfo("Export Complete", "Pad Helper JSON exported.")
        except Exception as exc:
            show_error_dialog(
                self.root,
                "JSON Export Error",
                "The extracted data could not be exported. Check the destination path and available disk space.",
                exc,
            )

    def load_json_file(self) -> None:
        file_path = filedialog.askopenfilename(
            title="Load Pad Helper Data",
            filetypes=[("JSON Files", "*.json")],
        )
        if not file_path:
            return

        try:
            document = load_pad_data_file(file_path)
            ttmt_data, ts_data = adapt_pad_data_document(document)
            self.state.ttmt_file_path = file_path
            self.state.ttmt_data = ttmt_data
            self.state.ts_data = ts_data
            self.state.source_metadata = document.get("sources", {})
            self.state.source_manifest = document.get("source_manifest", {})
            diagnostics = document.get("diagnostics", {})
            self.state.diagnostics = list(
                diagnostics.get("application", []) or []
            )
            self.state.ts_file_paths = [
                row.get("file", "")
                for row in self.state.source_metadata.get("tech_sheets", [])
            ]
            self.state.matched_ts_files = list(self.state.ts_file_paths)
            self.state.unmatched_ts_files = []
            self._add_missing_ts_diagnostics(
                ttmt_data.get("list_tab", {}).get("wells", []),
                ts_data,
            )

            self.lbl_ttmt_file.config(
                text=f"JSON: {os.path.basename(file_path)}"
            )
            self.lbl_matched_ts.config(text=str(len(ts_data)))
            self.lbl_unmatched_ts.config(text="0")
            self.lbl_status.config(
                text=self._pad_load_summary()
            )
            self.refresh_tabs()

            warnings = [
                str(item) for item in diagnostics.get("tmt", []) or []
            ]
            structured = list(diagnostics.get("tmt_details", []) or [])
            structured.extend(diagnostics.get("application", []) or [])
            for entries in (diagnostics.get("tech_sheets", {}) or {}).values():
                structured.extend(entries or [])
            for item in structured:
                if isinstance(item, dict):
                    warnings.append(
                        ExtractionDiagnostic.from_dict(item).operator_message()
                    )
                else:
                    warnings.append(str(item))
            for sheet in document.get("tech_sheets", []):
                warnings.extend(
                    f"{sheet.get('well_name', 'Tech Sheet')}: {warning}"
                    for warning in sheet.get("warnings", [])
                )
            if warnings:
                messagebox.showwarning(
                    "Extraction Warnings",
                    "Review the extracted data warnings:\n\n"
                    + "\n".join(warnings[:20]),
                )
        except Exception as exc:
            show_error_dialog(
                self.root,
                "JSON Load Error",
                "The selected JSON could not be loaded. Choose a valid Pad Helper JSON file or review its schema version.",
                exc,
            )

    def run(self) -> None:
        self.root.mainloop()
