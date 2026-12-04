"""Print JSON of each --order-id's ADC upload state in Benchling and rewrite the local mirror
(logs/status-adc-<env>.json) from it. Read-only against the tenant. Same output as
genscript_status.py:

  none      no completion marker and no ADC lots   -> not uploaded
  complete  a completion marker folder exists        -> fully uploaded
  partial   ADC lots exist but no marker             -> a half-finished / failed push

--source-order-id names a GenScript order the ADCs were made from: its state is re-checked into the
GenScript mirror, because the app holds an ADC upload back until that order reads complete.
"""

import argparse
import json
import sys

from dotenv import load_dotenv

from benchling_io import connect
from genscript_marker import list_markers
from genscript_status import has_any_lot as has_any_gs_lot
from genscript_status_cache import entry, write_states
from adc_lot_parse import LOT_ORDER_FIELD, MARKER_FOLDER, SCHEMAS, STATUS_MIRROR


def has_any_adc_lot(benchling, order_id: str, env: str) -> bool:
    """True at the first active ADC lot carrying this Order ID."""
    for page in benchling.custom_entities.list(schema_id=SCHEMAS[env]["adc_lot"],
                                               schema_fields={LOT_ORDER_FIELD: order_id}):
        for lot in page:
            f = lot.fields.get(LOT_ORDER_FIELD) if lot.fields else None
            if getattr(lot, "archive_record", None) is None and getattr(f, "value", None) == order_id:
                return True
    return False


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Report each ADC order's upload state in Benchling (read-only).")
    p.add_argument("--order-id", dest="order_ids", action="append", required=True,
                   help="Order id, e.g. WBPX10145. Repeatable.")
    p.add_argument("--source-order-id", dest="source_order_ids", action="append", default=[],
                   help="GenScript order to re-check alongside, e.g. C754JPVWG0. Repeatable.")
    p.add_argument("--env", choices=["test", "prod"], default="test")
    p.add_argument("--no-cache", action="store_true",
                   help="Print the states without refreshing the local mirror.")
    return p.parse_args(argv)


def main() -> int:
    load_dotenv()
    args = parse_args()
    benchling = connect(args.env)
    markers = list_markers(benchling, args.env, MARKER_FOLDER)
    out = {}
    for oid in (o.strip() for o in args.order_ids):
        if oid in markers:
            state = "complete"
        else:
            state = "partial" if has_any_adc_lot(benchling, oid, args.env) else "none"
        out[oid] = {"state": state}
    if not args.no_cache:
        write_states(args.env, {o: entry(v["state"]) for o, v in out.items()}, STATUS_MIRROR)
        sources = sorted({s.strip() for s in args.source_order_ids})
        if sources:
            gs_markers = list_markers(benchling, args.env)
            write_states(args.env, {s: entry(
                "complete" if s in gs_markers
                else "partial" if has_any_gs_lot(benchling, s, args.env) else "none") for s in sources})
    json.dump(out, sys.stdout)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
