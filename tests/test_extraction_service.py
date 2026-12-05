from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd

from logic.extraction_service import (
    ExtractionFailure,
    PadExtractionService,
    matching_wells,
)
from logic.pad_data_json import adapt_pad_data_document, load_pad_data_file, save_pad_data_file


def write_tmt(path: Path, pad_name: str = "Pad X") -> None:
    listing = pd.DataFrame([[""] * 10 for _ in range(23)])
    listing.iat[2, 1] = pad_name
    listing.iat[2, 3] = "Well A"
    listing.iat[2, 9] = 8
    listing.iat[3, 3] = "Well B"
    listing.iat[3, 9] = 9
    listing.iat[22, 1] = "Customer X"

    dispatch = pd.DataFrame([[""] * 33 for _ in range(12)])
    dispatch.iat[1, 8] = "Chemical A"
    dispatch.iat[1, 32] = "Chemical Z"
    dispatch.iat[3, 8] = 400
    dispatch.iat[10, 8] = "CA"
    dispatch.iat[6, 7] = "Last Stage Used Amount"
    dispatch.iat[6, 8] = 12.5
    dispatch.iat[6, 32] = 99

    bol = pd.DataFrame([[""] * 13 for _ in range(15)])
    bol.iat[10, 10] = 20000
    bol.iat[12, 1] = "SI-1"
    bol.iat[12, 2] = "2026-11-12 03:00"
    bol.iat[12, 3] = "Origin X"
    bol.iat[12, 4] = 55
    bol.iat[12, 5] = "LOAD-1"
    bol.iat[12, 6] = "PO-1"
    bol.iat[12, 7] = "PROP-1"
    bol.iat[12, 8] = "BOL-1"
    bol.iat[12, 9] = 1000
    bol.iat[12, 10] = 800
    bol.iat[12, 11] = "BOX-1"
    bol.iat[12, 12] = "Carrier X"
    bol.iat[14, 5] = "AFTER-BLANK-STOP"

    sand = pd.DataFrame([[""] * 9 for _ in range(15)])
    sand.iat[2, 1] = "Well A"
    sand.iat[2, 2] = 2
    sand.iat[3, 1] = "Well B"
    sand.iat[3, 2] = 1
    sand.iat[13, 1] = "Well A"
    sand.iat[13, 2] = 1
    sand.iat[13, 6] = 10000
    sand.iat[13, 8] = 9000
    sand.iat[14, 1] = "Well B"
    sand.iat[14, 2] = 1
    sand.iat[14, 6] = 12000
    sand.iat[14, 8] = 11000

    timelog = pd.DataFrame([[""] * 19 for _ in range(5)])
    with pd.ExcelWriter(path) as writer:
        for name, frame in (
            ("List", listing),
            ("ChemDispatch", dispatch),
            ("SandBOL", bol),
            ("SandInfo", sand),
            ("TimeLog", timelog),
            ("SetUp", pd.DataFrame([["x"]])),
            ("strapCharts", pd.DataFrame([["x"]])),
        ):
            frame.to_excel(writer, sheet_name=name, index=False, header=False)


def write_tech_sheet(path: Path, database_value: int | None = 10) -> None:
    info = pd.DataFrame([[""] * 4 for _ in range(35)])
    info.iat[21, 3] = "raw-D22"
    info.iat[22, 3] = "raw-D23"
    info.iat[30, 3] = "raw-D31"
    info.iat[34, 3] = "raw-D35"
    wellbore = pd.DataFrame([[""] * 6 for _ in range(34)])
    wellbore.iat[13, 2] = "Casing"
    wellbore.iat[13, 3] = 0
    wellbore.iat[13, 4] = 1000
    wellbore.iat[13, 5] = 0.01
    chem = pd.DataFrame([[""] * 7 for _ in range(7)])
    chem.iat[4, 4] = "Chemical A"
    chem.iat[4, 6] = "Chemical Z"
    chem.iat[5, 1] = 1
    chem.iat[5, 3] = "StageStrap"
    chem.iat[5, 4] = 5
    chem.iat[5, 6] = 7
    chem.iat[6, 1] = 2
    chem.iat[6, 3] = "StageStrap"
    chem.iat[6, 4] = ""
    chem.iat[6, 6] = 8
    design = pd.DataFrame([[""] * 54 for _ in range(2)])
    design.iat[0, 34] = "Name at AI"
    design.iat[0, 53] = "Name at BB"
    database = pd.DataFrame([[""] * 159 for _ in range(6)])
    database.iat[5, 18] = "Well A"
    database.iat[5, 19] = 1
    database.iat[5, 68] = "status value not yet interpreted"
    if database_value is not None:
        database.iat[5, 139] = database_value
        database.iat[5, 158] = 0
    with pd.ExcelWriter(path) as writer:
        for name, frame in (
            ("Info", info),
            ("Wellbore", wellbore),
            ("Chem", chem),
            ("Design", design),
            ("Database", database),
        ):
            frame.to_excel(writer, sheet_name=name, index=False, header=False)


class StandaloneExtractionTests(unittest.TestCase):
    def test_service_extracts_multiple_wells_and_exports_loadable_json(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tmt = root / "Pad.xlsx"
            ts_a = root / "Well A.xlsx"
            ts_b = root / "Well B.xlsx"
            output = root / "Pad.json"
            write_tmt(tmt)
            write_tech_sheet(ts_a)
            write_tech_sheet(ts_b)

            result = PadExtractionService().extract(tmt, [ts_a, ts_b])
            save_pad_data_file(output, result.document)
            document = load_pad_data_file(output)
            ttmt_data, ts_data = adapt_pad_data_document(document)

        self.assertEqual(result.summary["well_count"], 2)
        self.assertEqual(result.summary["missing_tech_sheets"], 0)
        self.assertEqual(set(ts_data), {"Well A", "Well B"})
        self.assertEqual(ttmt_data["sandbol_tab"]["records"][0]["load_number"], "LOAD-1")
        self.assertEqual(ttmt_data["sandbol_tab"]["warnings"], [])
        load = ttmt_data["sandbol_tab"]["records"][0]
        self.assertEqual(load["si_id"], "SI-1")
        self.assertEqual(load["origin_facility"], "Origin X")
        self.assertEqual(load["purchase_order"], "PO-1")
        self.assertEqual(load["propx_id"], "PROP-1")
        self.assertEqual(load["bol_ticket"], "BOL-1")
        self.assertEqual(load["individual_box_weight"], 1000)
        self.assertEqual(load["remaining_sand"], 800)
        self.assertEqual(load["box_number"], "BOX-1")
        self.assertEqual(load["carrier"], "Carrier X")
        self.assertEqual(len(document["pad"]["chemicals"]), 25)
        self.assertEqual(document["pad"]["chemicals"][-1]["source_column"], "AG")
        self.assertEqual(
            [item["source_column"] for item in document["pad"]["chemicals"]],
            [
                "I", "J", "K", "L", "M", "N", "O", "P", "Q", "R", "S", "T",
                "U", "V", "W", "X", "Y", "Z", "AA", "AB", "AC", "AD", "AE",
                "AF", "AG",
            ],
        )
        self.assertEqual(document["tech_sheets"][0]["chemical_positions"], [5, 7])
        self.assertEqual(
            ts_data["Well A"]["chem_tab"]["chemical_columns"],
            {"Chemical A": 5, "Chemical Z": 7},
        )
        self.assertEqual(document["tech_sheets"][0]["database"]["design_rows"][0]["values"]["AI"], "Name at AI")
        self.assertEqual(document["tech_sheets"][0]["database"]["design_rows"][0]["values"]["BB"], "Name at BB")
        self.assertEqual(
            document["tech_sheets"][0]["database"]["rows"][0]["actual_chemical_values"]["FC"],
            0,
        )
        database_row = document["tech_sheets"][0]["database"]["rows"][0]
        self.assertEqual(database_row["stage_record"], {"S": "Well A", "T": 1})
        self.assertEqual(
            database_row["completion_and_geometry_source_values"]["BQ"],
            "status value not yet interpreted",
        )
        usage_rows = ts_data["Well A"]["chem_tab"]["stage_strap_rows"]
        self.assertIsNone(usage_rows[1]["usage"]["Chemical A"])
        self.assertEqual(usage_rows[1]["usage"]["Chemical Z"], 8)
        self.assertEqual(document["tech_sheets"][0]["database"]["chemical_column_pairs"][-1], {
            "design_column": "BB",
            "database_column": "FC",
        })
        self.assertEqual(
            document["tech_sheets"][0]["info_cells"],
            {
                "D22": "raw-D22",
                "D23": "raw-D23",
                "D31": "raw-D31",
                "D35": "raw-D35",
            },
        )

    def test_unchanged_sources_are_reused_and_modified_rows_reported(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tmt = root / "Pad.xlsx"
            ts_a = root / "Well A.xlsx"
            write_tmt(tmt)
            write_tech_sheet(ts_a)
            service = PadExtractionService()
            first = service.extract(tmt, [ts_a])
            second = service.extract(tmt, [ts_a], first.document)

            self.assertTrue(second.summary["reused_tmt"])
            self.assertEqual(second.summary["reused_tech_sheets"], ["Well A.xlsx"])
            self.assertTrue(second.changes["unchanged"])
            self.assertEqual(second.changes["added"], [])
            self.assertEqual(second.changes["changed"], [])

            write_tmt(tmt, pad_name="Pad Y")
            tmt_changed = service.extract(tmt, [ts_a], second.document)
            self.assertFalse(tmt_changed.summary["reused_tmt"])
            self.assertEqual(
                tmt_changed.summary["reused_tech_sheets"],
                ["Well A.xlsx"],
            )

            write_tech_sheet(ts_a, database_value=22)
            third = service.extract(tmt, [ts_a], tmt_changed.document)

        self.assertTrue(third.summary["reused_tmt"])
        self.assertEqual(third.summary["reprocessed_tech_sheets"], ["Well A.xlsx"])
        self.assertIn("tech.Well A.database_rows:6", third.changes["changed"])

    def test_removed_validated_rows_are_retained_in_refresh_audit(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tmt = root / "Pad.xlsx"
            ts = root / "Well A.xlsx"
            write_tmt(tmt)
            write_tech_sheet(ts)
            service = PadExtractionService()
            previous = service.extract(tmt, [ts])

            write_tech_sheet(ts, database_value=None)
            refreshed = service.extract(tmt, [ts], previous.document)

        candidates = refreshed.document["refresh"]["removed_candidates"]
        self.assertTrue(candidates)
        self.assertTrue(
            all(item["status"] == "retained_unconfirmed" for item in candidates)
        )
        self.assertTrue(
            any("database_rows" in item["record_id"] for item in candidates)
        )

    def test_ambiguous_filename_is_not_guessed(self):
        self.assertEqual(
            matching_wells("Well A and Well B.xlsx", ["Well A", "Well B"]),
            ["Well A", "Well B"],
        )

    def test_cli_is_independently_launchable(self):
        repository_root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, str(repository_root / "extractor.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--tmt", result.stdout)
        self.assertIn("--output", result.stdout)

    def test_cli_extracts_json_without_main_application(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tmt = root / "Pad.xlsx"
            ts = root / "Well A.xlsx"
            output = root / "Pad.json"
            write_tmt(tmt)
            write_tech_sheet(ts)
            script = Path(__file__).resolve().parents[1] / "extractor.py"
            result = subprocess.run(
                [
                    sys.executable,
                    str(script),
                    "--tmt",
                    str(tmt),
                    "--ts",
                    str(ts),
                    "--output",
                    str(output),
                ],
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(output.exists())
            self.assertIn("Pad: Pad X", result.stdout)
            self.assertIn("JSON exported", result.stdout)

    def test_unreadable_tech_sheet_is_data_error_not_software_error(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            tmt = root / "Pad.xlsx"
            bad_ts = root / "Well A.xlsx"
            write_tmt(tmt)
            bad_ts.write_text("not an Excel file", encoding="utf-8")

            result = PadExtractionService().extract(tmt, [bad_ts])

        self.assertTrue(
            any(
                item.severity == "data_error"
                and item.file == "Well A.xlsx"
                and item.can_continue
                for item in result.diagnostics
            )
        )

    def test_unreadable_tmt_is_blocking_data_error(self):
        with TemporaryDirectory() as folder:
            tmt = Path(folder) / "Pad.xlsx"
            tmt.write_text("not an Excel file", encoding="utf-8")

            with self.assertRaises(ExtractionFailure) as raised:
                PadExtractionService().extract(tmt)

        diagnostic = raised.exception.diagnostics[0]
        self.assertEqual(diagnostic.severity, "data_error")
        self.assertFalse(diagnostic.can_continue)
        self.assertEqual(diagnostic.file, "Pad.xlsx")
        self.assertTrue(diagnostic.technical_details)


if __name__ == "__main__":
    unittest.main()