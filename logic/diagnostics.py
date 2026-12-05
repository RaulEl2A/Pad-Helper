"""Structured, operator-facing extraction diagnostics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Literal, Optional


DiagnosticSeverity = Literal["warning", "data_error", "software_error"]


@dataclass(frozen=True)
class ExtractionDiagnostic:
    severity: DiagnosticSeverity
    message: str
    action: str
    can_continue: bool
    affected_data: str
    file: Optional[str] = None
    worksheet: Optional[str] = None
    cell: Optional[str] = None
    code: Optional[str] = None
    technical_details: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def operator_message(self) -> str:
        location = []
        if self.file:
            location.append(self.file)
        if self.worksheet:
            location.append(self.worksheet)
        if self.cell:
            location.append(self.cell)
        prefix = ", ".join(location)
        details = self.message
        if prefix:
            details = f"{prefix}: {details}"
        continuation = (
            "Extraction can continue."
            if self.can_continue
            else "Extraction stopped."
        )
        return (
            f"{details} {self.action} {continuation} "
            f"Affected data: {self.affected_data}."
        )

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> "ExtractionDiagnostic":
        return cls(
            severity=value.get("severity", "warning"),
            message=value.get("message", "An extraction issue was reported."),
            action=value.get("action", "Review the source data."),
            can_continue=bool(value.get("can_continue", True)),
            affected_data=value.get("affected_data", "incomplete"),
            file=value.get("file"),
            worksheet=value.get("worksheet"),
            cell=value.get("cell"),
            code=value.get("code"),
            technical_details=value.get("technical_details"),
        )


def diagnostic_from_legacy_warning(
    message: str,
    *,
    file: Optional[str] = None,
    worksheet: Optional[str] = None,
) -> ExtractionDiagnostic:
    return ExtractionDiagnostic(
        severity="warning",
        message=message,
        action="Review the source workbook and confirm the extracted values.",
        can_continue=True,
        affected_data="may be incomplete or questionable",
        file=file,
        worksheet=worksheet,
    )