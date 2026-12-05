"""Standalone Tkinter interface for workbook-to-JSON extraction."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from typing import Any, List

from logic.diagnostics import ExtractionDiagnostic
from logic.excel_loader import ExcelLoader
from logic.extraction_service import (
    ExtractionFailure,
    ExtractionResult,
    PadExtractionService,
)
from logic.pad_data_json import load_pad_data_file, save_pad_data_file
from ui.diagnostic_dialogs import show_error_dialog


class StandaloneExtractor:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("Pad Helper Data Extractor")
        self.root.geometry("980x650")
        self.root.minsize(760, 500)

        self.tmt_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.tech_sheet_paths: List[str] = []
        self.previous_document: dict[str, Any] | None = None
        self.result: ExtractionResult | None = None
        self.displayed_diagnostics: List[ExtractionDiagnostic] = []
        self.results_queue: queue.Queue = queue.Queue()
        self.service = PadExtractionService(ExcelLoader())
        self._build()
        self.root.after(100, self._poll_queue)

    def _build(self) -> None:
        source = ttk.LabelFrame(self.root, text="Source Workbooks", padding=10)
        source.pack(fill="x", padx=10, pady=10)

        ttk.Label(source, text="TMT workbook").grid(row=0, column=0, sticky="w")
        ttk.Entry(source, textvariable=self.tmt_path).grid(
            row=0, column=1, sticky="ew", padx=8
        )
        ttk.Button(source, text="Browse...", command=self._choose_tmt).grid(
            row=0, column=2
        )

        ttk.Label(source, text="Tech Sheets").grid(row=1, column=0, sticky="nw", pady=(8, 0))
        self.ts_label = ttk.Label(source, text="No Tech Sheets selected", wraplength=680)
        self.ts_label.grid(row=1, column=1, sticky="w", padx=8, pady=(8, 0))
        ttk.Button(source, text="Select Files...", command=self._choose_tech_sheets).grid(
            row=1, column=2, sticky="n", pady=(8, 0)
        )

        ttk.Label(source, text="Previous JSON (optional)").grid(
            row=2, column=0, sticky="w", pady=(8, 0)
        )
        self.previous_label = ttk.Label(source, text="No previous extraction selected")
        self.previous_label.grid(row=2, column=1, sticky="w", padx=8, pady=(8, 0))
        ttk.Button(source, text="Load Previous...", command=self._choose_previous).grid(
            row=2, column=2, sticky="w", pady=(8, 0)
        )
        source.columnconfigure(1, weight=1)

        actions = ttk.Frame(self.root, padding=(10, 0, 10, 8))
        actions.pack(fill="x")
        self.extract_button = ttk.Button(
            actions,
            text="Extract Data",
            command=self._start_extraction,
        )
        self.extract_button.pack(side="left")
        self.export_button = ttk.Button(
            actions,
            text="Export JSON...",
            command=self._export,
            state="disabled",
        )
        self.export_button.pack(side="left", padx=8)
        self.status_label = ttk.Label(actions, text="Ready")
        self.status_label.pack(side="left", padx=12)
        self.progress = ttk.Progressbar(
            actions,
            mode="indeterminate",
            length=140,
        )
        self.progress.pack(side="right")

        self.summary_label = ttk.Label(
            self.root,
            text="No pad loaded",
            font=("Segoe UI", 11, "bold"),
            padding=(10, 4),
        )
        self.summary_label.pack(fill="x")

        diagnostics_frame = ttk.LabelFrame(self.root, text="Warnings and Errors", padding=8)
        diagnostics_frame.pack(fill="both", expand=True, padx=10, pady=(4, 10))
        columns = ("severity", "file", "worksheet", "cell", "message")
        self.diagnostics_tree = ttk.Treeview(
            diagnostics_frame,
            columns=columns,
            show="headings",
            height=12,
        )
        for column, title, width in (
            ("severity", "Type", 110),
            ("file", "File", 150),
            ("worksheet", "Worksheet / Well", 140),
            ("cell", "Cell", 75),
            ("message", "What happened", 440),
        ):
            self.diagnostics_tree.heading(column, text=title)
            self.diagnostics_tree.column(column, width=width, minwidth=60)
        vertical = ttk.Scrollbar(
            diagnostics_frame,
            orient="vertical",
            command=self.diagnostics_tree.yview,
        )
        self.diagnostics_tree.configure(yscrollcommand=vertical.set)
        self.diagnostics_tree.pack(side="left", fill="both", expand=True)
        vertical.pack(side="right", fill="y")

        footer = ttk.Frame(self.root, padding=(10, 0, 10, 10))
        footer.pack(fill="x")
        ttk.Button(footer, text="Show Details", command=self._show_details).pack(
            side="left"
        )

    def _choose_tmt(self) -> None:
        path = filedialog.askopenfilename(
            title="Select TMT Workbook",
            filetypes=[("Excel workbooks", "*.xlsx *.xlsm *.xls")],
        )
        if path:
            self.tmt_path.set(path)

    def _choose_tech_sheets(self) -> None:
        paths = filedialog.askopenfilenames(
            title="Select Tech Sheet Workbooks",
            filetypes=[("Excel workbooks", "*.xlsx *.xlsm *.xls")],
        )
        if paths:
            self.tech_sheet_paths = list(paths)
            self.ts_label.config(text="\n".join(paths))

    def _choose_previous(self) -> None:
        path = filedialog.askopenfilename(
            title="Select Previous Pad Helper JSON",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return
        try:
            self.previous_document = load_pad_data_file(path)
            self.previous_label.config(text=path)
        except Exception as exc:
            show_error_dialog(
                self.root,
                "Could Not Load Previous JSON",
                "The previous extraction could not be loaded. Select a valid Pad Helper JSON file.",
                exc,
            )

    def _start_extraction(self) -> None:
        if not self.tmt_path.get():
            messagebox.showwarning("TMT Workbook Required", "Select a TMT workbook first.")
            return
        self.extract_button.configure(state="disabled")
        self.export_button.configure(state="disabled")
        self.status_label.configure(text="Reading workbooks and validating records...")
        self.progress.start(12)
        self.summary_label.configure(text="Extraction in progress")
        for item in self.diagnostics_tree.get_children():
            self.diagnostics_tree.delete(item)
        tmt_path = self.tmt_path.get()
        tech_paths = list(self.tech_sheet_paths)
        previous_document = self.previous_document
        worker = threading.Thread(
            target=self._extract_worker,
            args=(tmt_path, tech_paths, previous_document),
            daemon=True,
        )
        worker.start()

    def _extract_worker(
        self,
        tmt_path: str,
        tech_paths: List[str],
        previous_document: dict[str, Any] | None,
    ) -> None:
        try:
            result = self.service.extract(
                tmt_path,
                tech_paths,
                previous_document,
            )
            self.results_queue.put(("success", result))
        except ExtractionFailure as exc:
            self.results_queue.put(("failure", exc.diagnostics))
        except Exception as exc:
            import traceback

            self.results_queue.put(
                (
                    "failure",
                    [
                        ExtractionDiagnostic(
                            severity="software_error",
                            message="An unexpected application error occurred while processing the workbook.",
                            action="Keep the source files unchanged and report this issue for a software correction.",
                            can_continue=False,
                            affected_data="no JSON was exported",
                            technical_details=traceback.format_exc(),
                        )
                    ],
                )
            )

    def _poll_queue(self) -> None:
        try:
            kind, payload = self.results_queue.get_nowait()
        except queue.Empty:
            self.root.after(100, self._poll_queue)
            return

        self.extract_button.configure(state="normal")
        self.progress.stop()
        if kind == "success":
            self.result = payload
            self.export_button.configure(state="normal")
            summary = payload.summary
            pad_name = summary.get("pad_name") or "Unknown pad"
            self.summary_label.configure(
                text=(
                    f"Pad loaded: {pad_name} | {summary['well_count']} wells | "
                    f"{summary['missing_tech_sheets']} missing Tech Sheets | "
                    f"{summary['warning_count']} warnings | "
                    f"{summary['data_error_count']} data errors | "
                    f"{summary['software_error_count']} software errors"
                )
            )
            self.status_label.configure(text="Extraction complete")
            self._display_diagnostics(payload.diagnostics)
        else:
            self.result = None
            self.summary_label.configure(text="Extraction did not complete")
            self.status_label.configure(text="Review the reported error")
            self._display_diagnostics(payload)
        self.root.after(100, self._poll_queue)

    def _display_diagnostics(self, diagnostics: List[ExtractionDiagnostic]) -> None:
        self.displayed_diagnostics = list(diagnostics)
        for index, diagnostic in enumerate(diagnostics):
            self.diagnostics_tree.insert(
                "",
                "end",
                iid=str(index),
                values=(
                    diagnostic.severity.replace("_", " ").title(),
                    diagnostic.file or "",
                    diagnostic.worksheet or "",
                    diagnostic.cell or "",
                    diagnostic.message,
                ),
            )

    def _show_details(self) -> None:
        selected = self.diagnostics_tree.selection()
        if not selected:
            return
        diagnostic = self._current_diagnostic(int(selected[0]))
        if diagnostic is None:
            return
        dialog = tk.Toplevel(self.root)
        dialog.title("Diagnostic Details")
        dialog.geometry("720x360")
        ttk.Label(
            dialog,
            text=diagnostic.operator_message(),
            wraplength=680,
            justify="left",
        ).pack(fill="x", padx=12, pady=12)
        text = tk.Text(dialog, wrap="word", height=12)
        text.pack(fill="both", expand=True, padx=12, pady=(0, 12))
        text.insert("1.0", diagnostic.technical_details or "No technical traceback was recorded.")
        text.configure(state="disabled")

    def _current_diagnostic(self, index: int) -> ExtractionDiagnostic | None:
        if index < len(self.displayed_diagnostics):
            return self.displayed_diagnostics[index]
        return None

    def _export(self) -> None:
        if self.result is None:
            return
        path = filedialog.asksaveasfilename(
            title="Export Pad Helper JSON",
            defaultextension=".json",
            filetypes=[("JSON files", "*.json")],
        )
        if not path:
            return
        try:
            save_pad_data_file(path, self.result.document)
            self.output_path.set(path)
            self.status_label.configure(text=f"Exported {path}")
        except Exception as exc:
            show_error_dialog(
                self.root,
                "Export Failed",
                "The JSON could not be exported. Check the destination and try again.",
                exc,
            )


def launch_extractor() -> None:
    root = tk.Tk()
    StandaloneExtractor(root)
    root.mainloop()