"""Undo an ADC order push: archive its tubes and boxes, rename + archive its ADC lots, drop its
completion marker. Genscript Lots and Sequences are never touched.

Usage: python scripts/dev-tools/adc_lot_cleanup.py --order-id WBPX10145 --env test [--dry-run]
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

from benchling_io import connect
from cleanup_run import (
    ANY_ARCHIVE_STATE,
    _active,
    _list_all,
    _name_held,
    archive_only,
    rename_and_archive,
)
from genscript_marker import archive_marker
from genscript_parse import BOX_SCHEMAS
from genscript_status_cache import set_state
from adc_lot_parse import LOT_ORDER_FIELD, MARKER_FOLDER, SCHEMAS, STATUS_MIRROR


def _value(entity, field: str):
    f = entity.fields.get(field) if entity.fields else None
    return getattr(f, "value", None)


def discover(benchling, order_id: str, env: str):
    all_lots = _list_all(lambda: benchling.custom_entities.list(
        schema_id=SCHEMAS[env]["adc_lot"], archive_reason=ANY_ARCHIVE_STATE), "adc_lots.list")
    lots = [e for e in all_lots if _name_held(e) and _value(e, LOT_ORDER_FIELD) == order_id]

    containers = {}
    for lot in lots:
        for c in _list_all(lambda lot=lot: benchling.containers.list(
                storage_contents_id=lot.id), "containers.list"):
            if _active(c):
                containers[c.id] = c.name

    box_schemas = set(BOX_SCHEMAS[env].values())
    boxes = {b.id: b.name for b in _list_all(
                 lambda: benchling.boxes.list(name_includes=order_id), "boxes.list")
             if _active(b) and (b.name or "").startswith(f"{order_id} ")
             and getattr(b.schema, "id", None) in box_schemas}

    # A push that died before the transfer leaves tubes with no contents; the box still holds them.
    for box_id in boxes:
        for c in _list_all(lambda box_id=box_id: benchling.containers.list(
                ancestor_storage_id=box_id), "containers.list"):
            if _active(c):
                containers[c.id] = c.name

    return {e.id: e.name for e in lots}, containers, boxes


def main() -> int:
    p = argparse.ArgumentParser(description="Archive an ADC order push.",
                                formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    p.add_argument("--order-id", required=True)
    p.add_argument("--env", choices=["test", "prod"], default="test")
    p.add_argument("--yes", action="store_true", help="Skip the confirmation prompt.")
    p.add_argument("--dry-run", action="store_true", help="List what would go, change nothing.")
    args = p.parse_args()

    load_dotenv()
    benchling = connect(args.env)
    print(f"Connected to {args.env} tenant; discovering order {args.order_id!r} ...")
    lots, containers, boxes = discover(benchling, args.order_id.strip(), args.env)
    for label, named in (("containers", containers), ("boxes", boxes), ("ADC lots", lots)):
        print(f"  {label}: {len(named)}")
        for name in sorted(set(named.values())):
            print(f"    {name}")
    total = len(lots) + len(containers) + len(boxes)
    if args.dry_run:
        print("--dry-run: nothing archived.")
        return 0
    order_id = args.order_id.strip()
    if total == 0:
        n_marker = archive_marker(benchling, order_id, args.env, MARKER_FOLDER)
        set_state(args.env, order_id, "none", STATUS_MIRROR)
        print("Nothing to clean up."
              + (f" Archived {n_marker} completion marker folder." if n_marker else ""))
        return 0
    if not args.yes:
        if input(f"\nArchive these {total} items in {args.env}? [y/N] ").strip().lower() \
                not in ("y", "yes"):
            print("Aborted.")
            return 1

    ts = time.strftime("%Y%m%d-%H%M%S")
    n_con = archive_only(benchling, list(containers), "container")
    n_box = archive_only(benchling, list(boxes), "box")
    n_lot = rename_and_archive(benchling, list(lots), "custom_entity", f"{ts}_adclot")
    n_marker = archive_marker(benchling, order_id, args.env, MARKER_FOLDER)
    failed = total - n_con - n_box - n_lot
    set_state(args.env, order_id, "partial" if failed else "none", STATUS_MIRROR)
    print(f"\n=== archived: {n_con} containers, {n_box} boxes, {n_lot} ADC lots, "
          f"{n_marker} marker | failed: {failed} ===")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
