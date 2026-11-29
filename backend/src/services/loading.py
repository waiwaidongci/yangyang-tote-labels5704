"""Truck loading: confirm scans, plan code assignments, confirm load receipts."""
from psycopg.errors import UniqueViolation

from src.database import pool
from src.domain import loading as planning
from src.errors import Problem
from src.models import audit, loading, runs

MAX_BOXES = 500
MAX_CODES = 2000
MODEL_KIND = "adaboost-stumps/v1"


def create_truck(data, actor_id):
    with pool.connection() as conn:
        truck, created = loading.create_truck(conn, data.name, actor_id)
        if created:
            audit.record(conn, actor_id, "truck.created", truck["id"], {"name": data.name})
    return truck


def list_trucks(limit, offset):
    with pool.connection() as conn:
        return loading.list_trucks(conn, limit, offset)


def detail(truck_id):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        counts = loading.stats(conn, truck_id)
        plan = loading.latest_plan(conn, truck_id)
    current = None
    if plan is not None:
        current = {"id": plan["id"], "scan_version": plan["scan_version"],
                   "stale": plan["scan_version"] != truck["scan_version"]}
    return {**truck, **counts, "current_plan": current}


def confirm_scans(truck_id, data, actor_id):
    with pool.connection() as conn:
        if loading.get_truck(conn, truck_id) is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        version = loading.apply_scans(conn, truck_id, actor_id, data.scans, data.retract)
        counts = loading.scan_counts(conn, truck_id)
        if counts["boxes"] > MAX_BOXES or counts["codes"] > MAX_CODES:
            raise Problem(422, "truck_capacity",
                          f"A truck holds at most {MAX_BOXES} boxes and {MAX_CODES} codes.")
        audit.record(conn, actor_id, "scan.confirmed", truck_id,
                     {"scan_version": version, "upserted": len(data.scans), "retracted": len(data.retract)})
    return {"truck_id": truck_id, "scan_version": version,
            "upserted": len(data.scans), "retracted": len(data.retract)}


def plan_view(plan, scan_version):
    return {**plan, "stale": plan["scan_version"] != scan_version}


def compute_plan(truck_id, actor_id):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        run = runs.latest_approved(conn)
        if run is None or not run["report"]:
            raise Problem(409, "model_missing", "Planning requires an approved model run.")
        model = run["report"].get("model")
        if not isinstance(model, dict) or model.get("kind") != MODEL_KIND:
            raise Problem(409, "model_unavailable", "The approved run has no scoring model. Submit a new run.")
        scan_rows = loading.scans(conn, truck_id)
        load_rows = loading.loads(conn, truck_id)
    result = planning.assemble(scan_rows, load_rows, model)
    with pool.connection() as conn:
        plan, created = loading.insert_plan(conn, truck_id, run["id"], truck["scan_version"], result, actor_id)
        if created:
            audit.record(conn, actor_id, "plan.computed", plan["id"],
                         {"truck_id": str(truck_id), "run_id": str(run["id"]),
                          "scan_version": truck["scan_version"],
                          "kept": result["kept"], "reprints": result["reprints"]})
        current = loading.get_truck(conn, truck_id)["scan_version"]
    return plan_view(plan, current), created


def current_plan(truck_id):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        plan = loading.latest_plan(conn, truck_id)
    if plan is None:
        raise Problem(404, "plan_missing", "No plan has been computed for this truck.")
    return plan_view(plan, truck["scan_version"])


def plan_detail(truck_id, plan_id):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        plan = loading.plan_by_id(conn, plan_id)
    if plan is None or plan["truck_id"] != truck_id:
        raise Problem(404, "plan_missing", "Plan was not found for this truck.")
    return plan_view(plan, truck["scan_version"])


def confirm_load(truck_id, data, actor_id):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id, lock=True)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        replay = loading.load_by_receipt(conn, truck_id, data.receipt_key)
        if replay is not None:
            if replay["box"] != data.box or replay["plan_id"] != data.plan_id:
                raise Problem(409, "receipt_conflict", "Receipt key already confirmed a different load.")
            return {**replay, "replayed": True}, False
        plan = loading.plan_by_id(conn, data.plan_id)
        if plan is None or plan["truck_id"] != truck_id:
            raise Problem(404, "plan_missing", "Plan was not found for this truck.")
        if plan["scan_version"] != truck["scan_version"]:
            raise Problem(409, "plan_stale",
                          "A confirmed scan correction requires a new plan before loading.")
        if loading.load_by_box(conn, truck_id, data.box) is not None:
            raise Problem(409, "box_loaded", "This box is already loaded on the truck.")
        assignment = next((row for row in plan["assignments"] if row["box"] == data.box), None)
        if assignment is None:
            raise Problem(409, "box_not_planned", "The plan has no assignment for this box.")
        if assignment["disposition"] == "loaded":
            raise Problem(409, "box_loaded", "This box is already loaded on the truck.")
        if assignment["disposition"] != "keep":
            raise Problem(409, "reprint_required",
                          "The plan assigns a reprint. Rescan the new label before loading.")
        try:
            receipt = loading.insert_load(conn, truck_id, data.box, assignment, plan,
                                          data.receipt_key, actor_id)
        except UniqueViolation:
            raise Problem(409, "code_taken",
                          "The code is already confirmed for another box on this truck.") from None
        audit.record(conn, actor_id, "load.confirmed", truck_id,
                     {"box": data.box, "code": assignment["code"], "plan_id": str(plan["id"]),
                      "receipt_key": data.receipt_key})
    return {**receipt, "replayed": False}, True


def list_loads(truck_id, limit, offset):
    with pool.connection() as conn:
        if loading.get_truck(conn, truck_id) is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        rows = loading.list_loads(conn, truck_id, limit, offset)
    return [{**row, "replayed": False} for row in rows]


def box_view(truck_id, box):
    with pool.connection() as conn:
        truck = loading.get_truck(conn, truck_id)
        if truck is None:
            raise Problem(404, "truck_missing", "Truck was not found.")
        load = loading.load_by_box(conn, truck_id, box)
        plan = loading.latest_plan(conn, truck_id)
    current = None
    if plan is not None:
        assignment = next((row for row in plan["assignments"] if row["box"] == box), None)
        if assignment is not None:
            current = {"plan_id": plan["id"], "scan_version": plan["scan_version"],
                       "stale": plan["scan_version"] != truck["scan_version"],
                       "disposition": assignment["disposition"],
                       "code": assignment["code"], "risk": assignment["risk"]}
    return {"truck_id": truck_id, "box": box,
            "loaded": {**load, "replayed": False} if load else None, "current": current}
