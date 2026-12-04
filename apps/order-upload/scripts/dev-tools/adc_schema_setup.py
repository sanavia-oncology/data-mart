"""Add the ADC lot fields and dropdown options to a tenant's ADC schemas. Idempotent.

Usage: python scripts/dev-tools/adc_schema_setup.py --env test [--dry-run]
"""

import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from dotenv import load_dotenv

from adc_lot_parse import (
    LOT_ADC_FIELD,
    LOT_ORDER_FIELD,
    LOT_PAYLOAD_FIELD,
    LOT_SHEET_FIELD,
    LOT_SOURCE_FIELD,
    DEFAULT_MANUFACTURER,
    MANUFACTURER_DROPDOWN,
    PAYLOAD_DROPDOWN,
    SCHEMAS,
)

PAYLOAD_OPTIONS = ["DXd", "TMT", "MMAE"]

# v3 only reports a field's kind as __typename; set-field-definitions wants the enum back.
TYPE_BY_TYPENAME = {
    "TextFieldDefinition":             "TEXT",
    "DecimalFieldDefinition":          "DECIMAL",
    "IntegerFieldDefinition":          "INTEGER",
    "DropdownLinkFieldDefinition":     "DROPDOWN",
    "CustomEntityLinkFieldDefinition": "CUSTOM_ENTITY_LINK",
    "AttachmentLinkFieldDefinition":   "ATTACHMENT_LINK",
}

# Lots made from a Genscript Lot have no ADC parent.
OPTIONAL = {"adc_lot": [LOT_ADC_FIELD]}

# Archived fields only show up in the v2 schema, with v2 type names.
TYPE_BY_V2 = {"text": "TEXT", "float": "DECIMAL", "integer": "INTEGER", "dropdown": "DROPDOWN",
              "entity_link": "CUSTOM_ENTITY_LINK", "blob_link": "ATTACHMENT_LINK"}

TASK_TIMEOUT_S = 300


def text(name: str, system_name: str) -> dict:
    return {"name": name, "systemName": system_name, "isRequired": False, "type": "TEXT"}


def decimal(name: str, system_name: str) -> dict:
    return {"name": name, "systemName": system_name, "isRequired": False, "type": "DECIMAL"}


def new_fields(env: str, payload_dropdown_id: str) -> dict:
    """{schema key: [new field definitions]} in display order."""
    return {
        "adc_lot": [
            {"name": LOT_PAYLOAD_FIELD, "systemName": "payload", "isRequired": False,
             "type": "DROPDOWN", "isMulti": False, "dropdownId": payload_dropdown_id},
            {"name": LOT_SOURCE_FIELD, "systemName": "genscript_lot",
             "isRequired": False, "type": "CUSTOM_ENTITY_LINK", "isMulti": False,
             "linkDefinitionId": SCHEMAS[env]["gs_lot"]},
            text(LOT_ORDER_FIELD, "order_id"),
            text("ADC #", "adc_number"),
            text("ADC ID", "adc_id"),
            text("Antibody Name", "antibody_name"),
            decimal("Amount (mg)", "amount_mg"),
            # Separate from "Purity by SEC-HPLC (%)": the manufacturer's sheet names no method.
            decimal("Purity (%)", "purity_percent"),
            # Text: WuXi reports these as "<0.27".
            text("FDRI (%)", "fdri_percent"),
            text("Endotoxin (EU/mg)", "endotoxin_eu_mg"),
            {"name": LOT_SHEET_FIELD, "systemName": "order_sheet", "isRequired": False,
             "type": "ATTACHMENT_LINK", "isMulti": False},
        ],
    }


def check(r: httpx.Response) -> dict:
    if r.status_code >= 300:
        sys.exit(f"ERROR: {r.request.method} {r.request.url.path} -> {r.status_code}: "
                 f"{r.text[:800]}")
    return r.json() if r.content else {}


def list_dropdowns(c: httpx.Client) -> dict:
    out, params = {}, {}
    while True:
        j = check(c.get("/api/v2/dropdowns", params=params))
        out.update({d["name"]: d["id"] for d in j["dropdowns"]})
        if not j.get("nextToken"):
            return out
        params = {"nextToken": j["nextToken"]}


def ensure_options(c: httpx.Client, dropdown_id: str, wanted: list[str], dry: bool) -> None:
    dd = check(c.get(f"/api/v2/dropdowns/{dropdown_id}"))
    before = {o["id"]: (o["name"], bool(o.get("archiveRecord"))) for o in dd["options"]}
    missing = [n for n in wanted if n not in {name for name, _ in before.values()}]
    if not missing:
        print(f"  dropdown {dd['name']!r}: options {wanted} already present")
        return
    print(f"  dropdown {dd['name']!r}: adding option(s) {missing}")
    if dry:
        return
    # Existing options go back with their ids; what PATCH does to omitted ones is undocumented.
    options = [{"id": o["id"], "name": o["name"]} for o in dd["options"]]
    check(c.patch(f"/api/v2/dropdowns/{dropdown_id}",
                  json={"options": options + [{"name": n} for n in missing]}))
    dd = check(c.get(f"/api/v2/dropdowns/{dropdown_id}"))
    after = {o["id"]: (o["name"], bool(o.get("archiveRecord"))) for o in dd["options"]}
    changed = {i: (v, after.get(i)) for i, v in before.items() if after.get(i) != v}
    if changed:
        sys.exit(f"ERROR: existing options of {dd['name']!r} changed: {changed}")
    still = [n for n in missing if n not in {name for name, _ in after.values()}]
    if still:
        sys.exit(f"ERROR: option(s) {still} not on {dd['name']!r} after PATCH")


def ensure_payload_dropdown(c: httpx.Client, dropdowns: dict, dry: bool) -> str:
    if PAYLOAD_DROPDOWN in dropdowns:
        ensure_options(c, dropdowns[PAYLOAD_DROPDOWN], PAYLOAD_OPTIONS, dry)
        return dropdowns[PAYLOAD_DROPDOWN]
    print(f"  dropdown {PAYLOAD_DROPDOWN!r}: creating with options {PAYLOAD_OPTIONS}")
    if dry:
        return "sfs_DRYRUN"
    registry_id = check(c.get("/api/v2/registries"))["registries"][0]["id"]
    return check(c.post("/api/v2/dropdowns", json={
        "name": PAYLOAD_DROPDOWN, "registryId": registry_id,
        "options": [{"name": n} for n in PAYLOAD_OPTIONS]}))["id"]


def field_definitions(c: httpx.Client, schema_id: str) -> list[dict]:
    j = check(c.get(f"/api/v3/custom-entity-schema/{schema_id}/field-definitions/items",
                    headers={"EARLY-ACCESS": "true"}))
    extra = [k for k in j if k != "items" and j[k]]
    if extra:
        sys.exit(f"ERROR: field list for {schema_id} looks paginated ({extra}); "
                 f"refusing to resend a partial list")
    return j["items"]


def archived_fields(c: httpx.Client, schema_id: str) -> list[dict]:
    """Archived fields as {id, type}: set-field-definitions rejects a list without them."""
    fds = check(c.get(f"/api/v2/entity-schemas/{schema_id}"))["fieldDefinitions"]
    gone = [f for f in fds if f.get("archiveRecord")]
    unknown = sorted({f["type"] for f in gone} - TYPE_BY_V2.keys())
    if unknown:
        sys.exit(f"ERROR: schema {schema_id} has archived field kind(s) this script "
                 f"can't resend: {unknown}")
    return [{"id": f["id"], "type": TYPE_BY_V2[f["type"]]} for f in gone]


def fingerprint(f: dict) -> tuple:
    return (f["name"], f["__typename"], f["isRequired"], f["archived"],
            (f.get("linkDefinition") or {}).get("id"))


def wait_task(c: httpx.Client, accepted: dict) -> None:
    uri = accepted.get("pollingUri")
    if not uri:
        sys.exit(f"ERROR: no pollingUri in {accepted}")
    start = time.time()
    while time.time() - start < TASK_TIMEOUT_S:
        task = check(c.get(uri))
        status = str(task.get("status", "")).upper()
        if status not in ("RUNNING", "PENDING", "QUEUED", "IN_PROGRESS"):
            if status not in ("SUCCEEDED", "SUCCESS", "COMPLETED"):
                sys.exit(f"ERROR: schema task ended {status!r}: {task}")
            return
        time.sleep(2)
    sys.exit(f"ERROR: schema task still running after {TASK_TIMEOUT_S}s: {uri}")


def ensure_fields(c: httpx.Client, schema_id: str, wanted: list[dict], optional: list[str],
                  dry: bool) -> None:
    current = field_definitions(c, schema_id)
    have = {f["name"] for f in current}
    to_add = [f for f in wanted if f["name"] not in have]
    relax = {f["id"]: f["name"] for f in current if f["name"] in optional and f["isRequired"]}
    print(f"  schema {schema_id}: {len(current)} field(s), adding "
          f"{[f['name'] for f in to_add] or 'nothing'}, making optional "
          f"{sorted(relax.values()) or 'nothing'}")
    if not (to_add or relax) or dry:
        return
    unknown = sorted({f["__typename"] for f in current} - TYPE_BY_TYPENAME.keys())
    if unknown:
        sys.exit(f"ERROR: schema {schema_id} has field kind(s) this script can't resend: {unknown}")
    keep = [{"id": f["id"], "type": TYPE_BY_TYPENAME[f["__typename"]],
             **({"isRequired": False} if f["id"] in relax else {})} for f in current]
    wait_task(c, check(c.post(
        f"/api/v3/custom-entity-schema/{schema_id}:set-field-definitions",
        json={"fieldDefinitions": keep + archived_fields(c, schema_id) + to_add})))
    after = {f["id"]: fingerprint(f) for f in field_definitions(c, schema_id)}
    want = {f["id"]: fingerprint({**f, "isRequired": f["isRequired"] and f["id"] not in relax})
            for f in current}
    changed = {i: (w, after.get(i)) for i, w in want.items() if after.get(i) != w}
    if changed:
        sys.exit(f"ERROR: fields on {schema_id} are not as intended: {changed}")
    names_after = {v[0] for v in after.values()}
    lost = [f["name"] for f in to_add if f["name"] not in names_after]
    if lost:
        sys.exit(f"ERROR: field(s) {lost} not on {schema_id} after the update")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--env", choices=["test", "prod"], default="test")
    p.add_argument("--dry-run", action="store_true", help="Print the changes, write nothing.")
    args = p.parse_args()
    if args.env == "prod":
        sys.exit("ERROR: prod schema changes are not enabled in this script yet")

    load_dotenv()
    url = os.environ.get(f"BENCHLING_{args.env.upper()}_TENANT_URL")
    key = os.environ.get(f"BENCHLING_{args.env.upper()}_API_KEY")
    if not (url and key):
        sys.exit(f"ERROR: set BENCHLING_{args.env.upper()}_TENANT_URL and _API_KEY in .env")
    c = httpx.Client(base_url=url.rstrip("/"), auth=(key, ""), timeout=120)

    print(f"{args.env} tenant" + (" (dry run)" if args.dry_run else ""))
    dropdowns = list_dropdowns(c)
    if MANUFACTURER_DROPDOWN not in dropdowns:
        sys.exit(f"ERROR: dropdown {MANUFACTURER_DROPDOWN!r} not found")
    ensure_options(c, dropdowns[MANUFACTURER_DROPDOWN], [DEFAULT_MANUFACTURER], args.dry_run)
    payload_id = ensure_payload_dropdown(c, dropdowns, args.dry_run)
    for key_, wanted in new_fields(args.env, payload_id).items():
        ensure_fields(c, SCHEMAS[args.env][key_], wanted, OPTIONAL.get(key_, []), args.dry_run)
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
