"""Tkinter dialogs that keep technical tracebacks out of primary messages."""

from __future__ import annotations

import traceback
import tkinter as tk
from tkinter import ttk
from typing import Optional


def show_error_dialog(
    parent: tk.Misc,
    title: str,
    message: str,
    exception: Optional[BaseException] = None,
) -> None:
    details = (
        "".join(
            traceback.format_exception(
                type(exception), exception, exception.__traceback__
            )
        )
        if exception is not None
        else "No technical traceback was recorded."
    )

    dialog = tk.Toplevel(parent)
    dialog.title(title)
    dialog.transient(parent)
    dialog.geometry("620x260")
    dialog.minsize(480, 200)
    ttk.Label(
        dialog,
        text=message,
        wraplength=570,
        justify="left",
    ).pack(fill="x", padx=14, pady=14)

    details_frame = ttk.Frame(dialog)
    text = tk.Text(details_frame, wrap="word", height=8)
    scrollbar = ttk.Scrollbar(details_frame, orient="vertical", command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    text.insert("1.0", details)
    text.configure(state="disabled")
    text.pack(side="left", fill="both", expand=True)
    scrollbar.pack(side="right", fill="y")
    visible = False

    def toggle_details() -> None:
        nonlocal visible
        if visible:
            details_frame.pack_forget()
            details_button.configure(text="Show Details")
        else:
            details_frame.pack(fill="both", expand=True, padx=14, pady=(0, 10))
            details_button.configure(text="Hide Details")
        visible = not visible

    buttons = ttk.Frame(dialog)
    buttons.pack(fill="x", padx=14, pady=(0, 12))
    details_button = ttk.Button(buttons, text="Show Details", command=toggle_details)
    details_button.pack(side="left")
    ttk.Button(buttons, text="Close", command=dialog.destroy).pack(side="right")