# Extraction Data Inventory

## Current JSON Data

The standalone extractor currently preserves these source fields:

- TMT pad/customer values; listed wells, API/ticket identifiers, planned stages, and completed-stage summaries.
- TMT ChemDispatch names, product codes, current quantity values, dynamically located Last Stage Used Amount values, and original I:AG column positions. Quantity units are unknown in the source mapping and remain null in JSON.
- SandInfo completed-stage rows and per-stage design/actual values, using the existing parser's B/C and B/C/G/I positions. These positions still need confirmation against a representative workbook.
- SandBOL K11 inventory and B:M records from row 13 through the first blank load-number cell in F. Miles, individual box weight, and remaining sand are retained as numbers when valid, but their units are not assigned. Other identifiers and values are retained without inferred meaning.
- Existing TimeLog event, completion, timestamp, duration, well, and stage fields.
- Tech Sheet Info cells D22, D23, D31, and D35 as raw values without inferred meanings.
- Tech Sheet Wellbore pipe sections and survey rows using the current parser positions.
- Tech Sheet Chem StageStrap values with their source chemical column positions. Empty values remain null; units remain unknown.
- Tech Sheet Design AI:BB and Database S:T, BQ:BT, EJ:FC source values, with the fixed AI:BB to EJ:FC position map preserved. BQ:BT remains uninterpreted until its completion/status semantics are verified.

## Additional Handoff Inputs Needed

A reliable shift-handoff snapshot will need a defined reporting cutoff and timezone, confirmed completed-stage status, stage timestamps, and authoritative current sand and chemical inventory values with verified units and measurement timestamps. The current parsers do not establish all of those fields. SandBOL provides load, arrival, origin, distance, purchase-order, PropX, BOL, box, remaining-sand, and carrier source values, but does not by itself establish the pad's reconciled inventory or delivery status.

## Refresh and External Sources

The JSON source manifest stores file hashes, and refresh reports added, changed, unchanged, and removed-candidate records. Removed records are retained only in the refresh audit as unconfirmed; they are not silently restored to current calculation inputs. The document structure is versioned and source-oriented, but no API ingestion, live integration, scheduler, or handoff report generation is implemented.

## Verification Boundary

The repository currently has no operational TMT or Tech Sheet workbook examples. Automated fixtures validate parser mechanics and the stated coordinates, not real-world workbook compatibility. Confirm cell meanings, row conventions, units, and stage completion semantics against representative, appropriately redacted workbooks before operational use.
