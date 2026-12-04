"""Parse an ADC conjugation order CSV and build its Benchling payloads — no network.
Companion to adc_lot_uploader.py; tube/box handling is shared with genscript_parse.py.
"""

import sys
from pathlib import Path

import pandas as pd

from benchling_sdk.models import CustomEntityBulkCreate, NamingStrategy

from genscript_parse import (
    PER_TUBE_COLUMNS,
    SCHEMAS as GS_SCHEMAS,
    build_tubes as gs_build_tubes,
    empty_to_none,
    make_fields,
    to_float,
)

SCHEMAS = {
    "test": {
        "adc_lot":   "ts_Zk2xHRMr",
        "gs_lot":    GS_SCHEMAS["test"]["lot"],
        "container": GS_SCHEMAS["test"]["container"],
    },
    "prod": {
        "adc_lot":   "ts_wdCpY1VX",
        "gs_lot":    GS_SCHEMAS["prod"]["lot"],
        "container": GS_SCHEMAS["prod"]["container"],
    },
}

MANUFACTURER_DROPDOWN = "Manufacturer"
DEFAULT_MANUFACTURER = "WuXi XDC"
PAYLOAD_DROPDOWN = "ADC Payload"

# Kept apart from the GenScript marker folder and status mirror.
MARKER_FOLDER = "ADC Upload Markers"
STATUS_MIRROR = "status-adc"

LOT_ADC_FIELD = "Antibody Drug Conjugate"
LOT_PAYLOAD_FIELD = "Payload"
LOT_SOURCE_FIELD = "Genscript Lot"
LOT_ORDER_FIELD = "Order ID"
LOT_SHEET_FIELD = "Order Sheet"
LOT_MANUFACTURER_FIELD = "Manufacturer"

# CSV column -> ADC Lot field, transform, required.
LOT_FIELDS: list[tuple[str, str, callable, bool]] = [
    ("Order ID",              LOT_ORDER_FIELD,             empty_to_none, True),
    ("Lot No",                "Lot Number",                empty_to_none, True),
    ("ADC #",                 "ADC #",                     empty_to_none, False),
    ("ADC ID",                "ADC ID",                    empty_to_none, False),
    ("Antibody",              "Antibody Name",             empty_to_none, False),
    ("Amount(mg)",            "Amount (mg)",               to_float,      False),
    ("DAR",                   "Drug Antibody Ratio (DAR)", to_float,      True),
    ("Purity(%)",             "Purity (%)",                to_float,      False),
    ("FDRI(%)",               "FDRI (%)",                  empty_to_none, False),
    ("Endotoxin(EU/mg)",      "Endotoxin (EU/mg)",         empty_to_none, False),
    ("Concentration(mg/ml)",  "Concentration (mg/mL)",     to_float,      True),
    ("Buffer",                "Diluent",                   empty_to_none, False),
]

# Not lot fields themselves, but every row needs them to name and link the lot.
IDENTITY_COLUMNS = ["payload", "Manufacturer", "source_gs_lot_no", "assembly_id_alias",
                    "merge_date"]

REQUIRED_CSV_COLUMNS = (
    [csv for csv, _, _, req in LOT_FIELDS if req] + IDENTITY_COLUMNS + PER_TUBE_COLUMNS
)

_TEXT_COLS = tuple(
    [csv for csv, _, t, _ in LOT_FIELDS if t is empty_to_none]
    + IDENTITY_COLUMNS + PER_TUBE_COLUMNS
)

NAME_SEP = " - "


def lot_name_for(row) -> str:
    return NAME_SEP.join([row["assembly_id_alias"], row["payload"], row["Lot No"]])


def read_csv(path: Path) -> pd.DataFrame:
    head = pd.read_csv(path, nrows=0)
    missing = [c for c in REQUIRED_CSV_COLUMNS if c not in head.columns]
    if missing:
        sys.exit(f"[LOCAL_PARSE] ERROR: CSV missing required columns: {missing}")
    text_cols = [c for c in _TEXT_COLS if c in head.columns]
    df = pd.read_csv(path, dtype={c: str for c in text_cols})
    for col in text_cols:
        df[col] = df[col].fillna("").astype(str).str.strip()
    problems = []
    for col in [csv for csv, _, _, req in LOT_FIELDS if req] + IDENTITY_COLUMNS:
        blank = df.index[df[col].isna() | (df[col].astype(str).str.strip() == "")].tolist()
        if blank:
            problems.append(f"blank {col!r} on row(s) {blank}")
    if df["Order ID"].nunique() > 1:
        problems.append(f"more than one Order ID: {sorted(df['Order ID'].unique())}")
    names = df.apply(lot_name_for, axis=1)
    dupes = sorted(names[names.duplicated()].unique())
    if dupes:
        problems.append(f"duplicate ADC lot name(s): {dupes}")
    if problems:
        sys.exit("[LOCAL_PARSE] ERROR: " + "; ".join(problems))
    return df.reset_index(drop=True)


def build_tubes(df: pd.DataFrame) -> list[list[dict]]:
    """genscript_parse.build_tubes, with vol None on rows whose Volume(ml) is blank."""
    blank = df["Volume(ml)"] == ""
    # Position stands in so the shared per-tube length check still passes.
    tubes_by_row = gs_build_tubes(
        df.assign(**{"Volume(ml)": df["Volume(ml)"].where(~blank, df["Position"])}))
    for i in df.index[blank]:
        for t in tubes_by_row[i]:
            t["vol"] = None
    return tubes_by_row


def lot_fields_for(row, tubes: list[dict], payload_id: str, source_lot_id: str,
                   manufacturer_id: str, sheet_blob_id: str | None) -> dict:
    out = {b: tx(row[csv]) for csv, b, tx, _ in LOT_FIELDS if csv in row.index}
    out[LOT_PAYLOAD_FIELD] = payload_id
    out[LOT_SOURCE_FIELD] = source_lot_id
    out[LOT_MANUFACTURER_FIELD] = manufacturer_id
    out[LOT_SHEET_FIELD] = sheet_blob_id
    out["Units (tubes)"] = len(tubes)
    # A total over tubes of unknown volume would read as a measurement.
    if all(t["vol"] not in (None, "") for t in tubes):
        out["Volume (mL)"] = round(sum(float(t["vol"]) for t in tubes), 4)
    return out


def build_lot_payloads(df: pd.DataFrame, registry_id: str, tubes_by_row: list[list[dict]],
                       payload_ids: dict, source_lot_ids: dict, manufacturer_ids: dict,
                       sheet_blob_id: str | None, env: str) -> list:
    return [
        CustomEntityBulkCreate(
            name=lot_name_for(row),
            registry_id=registry_id,
            schema_id=SCHEMAS[env]["adc_lot"],
            naming_strategy=NamingStrategy.NEW_IDS,
            fields=make_fields(lot_fields_for(
                row, tubes_by_row[i], payload_ids[row["payload"]],
                source_lot_ids[row["source_gs_lot_no"]], manufacturer_ids[row["Manufacturer"]],
                sheet_blob_id)),
        )
        for i, row in df.iterrows()
    ]
