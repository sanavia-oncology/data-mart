"""Push an ADC conjugation order CSV to Benchling: ADC lots linked to their source
Genscript Lot, boxes, tubes.

Run: python adc_lot_uploader.py --csv merged.csv --location loc_xxx
Undo: python dev-tools/adc_lot_cleanup.py --order-id <order>
"""

import argparse
import sys
from pathlib import Path

from benchling_sdk.models import ContainerBulkUpdateItem, ContainerQuantity
from dotenv import load_dotenv

from benchling_io import chunked, connect, log
from genscript_parse import (
    CONTAINER_TYPE,
    build_box_payloads,
    build_container_payloads,
    build_transfer_requests,
    flatten,
    validate_tubes,
)
from genscript_marker import write_marker
from genscript_status_cache import set_state
from genscript_upload import create_boxes, entity_field, resolve_dropdown, run_bulk
from adc_lot_parse import (
    LOT_FIELDS,
    LOT_MANUFACTURER_FIELD,
    LOT_PAYLOAD_FIELD,
    LOT_SHEET_FIELD,
    LOT_SOURCE_FIELD,
    MANUFACTURER_DROPDOWN,
    MARKER_FOLDER,
    PAYLOAD_DROPDOWN,
    SCHEMAS,
    STATUS_MIRROR,
    build_lot_payloads,
    build_tubes,
    lot_name_for,
    read_csv,
    to_float,
)

BATCH_SIZE_DEFAULT = 100

LOT_FIELD_TYPES = {
    **{field: "float" if tx is to_float else "text" for _, field, tx, _ in LOT_FIELDS},
    LOT_PAYLOAD_FIELD: "dropdown",
    LOT_SOURCE_FIELD: "entity_link",
    LOT_MANUFACTURER_FIELD: "dropdown",
    LOT_SHEET_FIELD: "blob_link",
    "Units (tubes)": "integer",
    "Volume (mL)": "float",
}


def _rows(*keys):
    return lambda r: next((r.get(k) for k in keys if r.get(k)), [])


def _value(entity, field: str):
    f = entity.fields.get(field) if entity.fields else None
    return getattr(f, "value", None)


def assert_fields(benchling, schema_id: str, expected: dict) -> None:
    """Exit unless every expected field exists on the schema with the expected type."""
    schema = benchling.schemas.get_entity_schema_by_id(schema_id)
    found = {f.name: getattr(getattr(f, "type", None), "value", "?")
             for f in schema.field_definitions if getattr(f, "archive_record", None) is None}
    bad = [f"{n!r} ({found.get(n, 'missing')}, want {t})"
           for n, t in expected.items() if found.get(n) != t]
    if bad:
        sys.exit(f"[BENCHLING_PUSH] ERROR: schema {schema.name!r} ({schema_id}) is not ready: "
                 + "; ".join(bad) + " — run scripts/dev-tools/adc_schema_setup.py")


def resolve_source_lots(benchling, df, env: str) -> dict:
    """{Genscript Lot No: lot entity}; exits unless each resolves to one lot with the row's alias."""
    out, problems = {}, []
    for lot_no in sorted(df["source_gs_lot_no"].unique()):
        hits = [e for page in benchling.custom_entities.list(
                    schema_id=SCHEMAS[env]["gs_lot"], schema_fields={"Lot No": lot_no})
                for e in page if e.archive_record is None and _value(e, "Lot No") == lot_no]
        if len(hits) != 1:
            problems.append(f"{lot_no!r} matches {len(hits)} Genscript Lot(s)")
            continue
        out[lot_no] = hits[0]
        aliases = set(df.loc[df["source_gs_lot_no"] == lot_no, "assembly_id_alias"])
        if aliases != {_value(hits[0], "assembly_id_alias")}:
            problems.append(f"{lot_no!r} is {_value(hits[0], 'assembly_id_alias')!r} on the "
                            f"tenant but {sorted(aliases)} in the CSV")
    if problems:
        sys.exit("[BENCHLING_PUSH] ERROR: source Genscript Lot(s): " + "; ".join(problems))
    return out


def find_by_name(benchling, schema_id: str, names: list[str]) -> dict:
    """{name: [active entities]} for exact-name matches on a custom-entity schema."""
    found: dict = {}
    for chunk in chunked(sorted(set(names)), 100):
        for page in benchling.custom_entities.list(schema_id=schema_id,
                                                   names_any_of_case_sensitive=chunk):
            for e in page:
                if e.archive_record is None and e.name in chunk:
                    found.setdefault(e.name, []).append(e)
    return found


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Push an ADC conjugation order CSV to Benchling.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--csv", required=True)
    p.add_argument("--env", choices=["test", "prod"], default="test")
    p.add_argument("--location", required=True, metavar="LOC_ID",
                   help="Benchling location id (loc_…) where new boxes will be placed.")
    p.add_argument("--batch-size", type=int, default=BATCH_SIZE_DEFAULT)
    return p.parse_args(argv)


def main() -> int:
    load_dotenv()
    args = parse_args()
    env, chunk_size = args.env, args.batch_size

    csv_path = Path(args.csv)
    if not csv_path.exists():
        sys.exit(f"[LOCAL_PARSE] ERROR: CSV not found: {csv_path}")
    df = read_csv(csv_path)
    tubes_by_row = build_tubes(df)
    validate_tubes(tubes_by_row)
    flat = flatten(tubes_by_row)
    order_id = df["Order ID"].iloc[0]
    log("LOCAL_PARSE", f"order {order_id}: {len(df)} ADC lot row(s) -> {len(flat)} tube(s)")

    benchling = connect(env)
    log("BENCHLING_PUSH", f"connected to {env} tenant")
    registry_id = benchling.registry.registries()[0].id

    assert_fields(benchling, SCHEMAS[env]["adc_lot"], LOT_FIELD_TYPES)
    container_type_id = resolve_dropdown(benchling, "Container Type", CONTAINER_TYPE)
    manufacturer_ids = {m: resolve_dropdown(benchling, MANUFACTURER_DROPDOWN, m)
                        for m in sorted(df["Manufacturer"].unique())}
    payload_ids = {p: resolve_dropdown(benchling, PAYLOAD_DROPDOWN, p)
                   for p in sorted(df["payload"].unique())}
    try:
        benchling.locations.get_by_id(args.location)
    except Exception as e:
        sys.exit(f"[BENCHLING_PUSH] ERROR: location {args.location!r} not usable: {e}")

    source_lots = resolve_source_lots(benchling, df, env)
    log("BENCHLING_PUSH", f"resolved {len(source_lots)} source Genscript Lot(s)")

    taken = find_by_name(benchling, SCHEMAS[env]["adc_lot"],
                         [lot_name_for(r) for _, r in df.iterrows()])
    if taken:
        sys.exit(f"[BENCHLING_PUSH] ERROR: ADC lot(s) already on the tenant: {sorted(taken)}")

    stage = "BENCHLING_PUSH"
    try:
        sheet_blob_id = benchling.blobs.create_from_file(csv_path, mime_type="text/csv").id
        log(stage, f"uploaded order sheet {csv_path.name} -> {sheet_blob_id}")

        log(stage, f"creating {len(df)} ADC lot(s) ...")
        lot_entries = run_bulk(
            benchling,
            build_lot_payloads(df, registry_id, tubes_by_row, payload_ids,
                               {no: lot.id for no, lot in source_lots.items()},
                               manufacturer_ids, sheet_blob_id, env),
            "adc lots", chunk_size,
            submit=benchling.custom_entities.bulk_create,
            extract=_rows("customEntities", "custom_entities"))
        lot_ids = [entity_field(e, "id") for e in lot_entries]

        box_payloads = build_box_payloads(tubes_by_row, order_id, args.location, env)
        log(stage, f"creating {len(box_payloads)} box(es) ...")
        box_id_by_key = create_boxes(benchling, box_payloads)

        log(stage, f"creating {len(flat)} container(s) ...")
        container_entries = run_bulk(
            benchling,
            build_container_payloads(flat, df, box_id_by_key, container_type_id, env,
                                     name_for=lot_name_for),
            "containers", chunk_size,
            submit=benchling.containers.bulk_create, extract=_rows("containers"))
        container_ids = [entity_field(e, "id") for e in container_entries]

        log(stage, f"transferring ADC lots into {len(flat)} container(s) ...")
        # Only a transfer sets a tube's contents: an unknown volume goes in as 0, blanked below.
        run_bulk(benchling,
                 build_transfer_requests([(i, {**t, "vol": t["vol"] or 0}) for i, t in flat],
                                         df, lot_ids, container_ids),
                 "transfers", chunk_size,
                 submit=benchling.containers.transfer_into_containers)
        unknown = [c for c, (_, t) in zip(container_ids, flat) if t["vol"] is None]
        if unknown:
            log(stage, f"blanking the volume of {len(unknown)} container(s) ...")
            run_bulk(benchling,
                     [ContainerBulkUpdateItem(container_id=c, quantity=ContainerQuantity(
                         value=None, units=None)) for c in unknown],
                     "volumes", chunk_size, submit=benchling.containers.bulk_update)
    except Exception as e:
        log(stage, f"FAILED: {e}")
        raise

    log(stage, f"{len(df)} ADC lot(s) / {len(flat)} tube(s) uploaded")
    # Last, so a marker only ever stands for a finished push; a failed write doesn't undo the upload.
    try:
        mid = write_marker(benchling, order_id, env, MARKER_FOLDER)
        set_state(env, order_id, "complete", STATUS_MIRROR)
        log(stage, f"upload complete — wrote marker {mid}")
    except Exception as e:
        log(stage, f"WARNING: upload succeeded but marker write failed: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
