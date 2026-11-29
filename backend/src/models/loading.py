from uuid import uuid4

from psycopg.types.json import Jsonb


TRUCK = "id, name, scan_version, created_at"
PLAN = "id, truck_id, run_id, scan_version, kept, reprints, loaded, total_risk, assignments, created_at"
RECEIPT = "truck_id, box, code, risk, plan_id, scan_version, receipt_key, loaded_at"


def create_truck(conn, name, actor_id):
    created = conn.execute(
        f"INSERT INTO trucks(id,name,created_by) VALUES (%s,%s,%s) "
        f"ON CONFLICT(name) DO NOTHING RETURNING {TRUCK}",
        (uuid4(), name, actor_id),
    ).fetchone()
    if created:
        return created, True
    return conn.execute(f"SELECT {TRUCK} FROM trucks WHERE name=%s", (name,)).fetchone(), False


def get_truck(conn, truck_id, lock=False):
    statement = f"SELECT {TRUCK} FROM trucks WHERE id=%s"
    if lock:
        statement += " FOR UPDATE"
    return conn.execute(statement, (truck_id,)).fetchone()


def list_trucks(conn, limit, offset):
    return conn.execute(
        f"SELECT {TRUCK} FROM trucks ORDER BY created_at DESC, id DESC LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def apply_scans(conn, truck_id, actor_id, entries, retracts):
    """Confirm a scan batch: bump the truck version, then upsert and retract."""
    version = conn.execute(
        "UPDATE trucks SET scan_version=scan_version+1 WHERE id=%s RETURNING scan_version",
        (truck_id,),
    ).fetchone()["scan_version"]
    for entry in entries:
        conn.execute(
            """INSERT INTO scans(truck_id,box,code,measurement,scanned_by) VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT(truck_id,box,code) DO UPDATE
            SET measurement=EXCLUDED.measurement, scanned_at=now(), scanned_by=EXCLUDED.scanned_by""",
            (truck_id, entry.box, entry.code, Jsonb(entry.measurement.model_dump()), actor_id),
        )
    for ref in retracts:
        conn.execute("DELETE FROM scans WHERE truck_id=%s AND box=%s AND code=%s",
                     (truck_id, ref.box, ref.code))
    return version


def scan_counts(conn, truck_id):
    return conn.execute(
        "SELECT count(DISTINCT box) AS boxes, count(DISTINCT code) AS codes FROM scans WHERE truck_id=%s",
        (truck_id,),
    ).fetchone()


def scans(conn, truck_id):
    return conn.execute(
        "SELECT box, code, measurement, scanned_at FROM scans WHERE truck_id=%s ORDER BY box, code",
        (truck_id,),
    ).fetchall()


def loads(conn, truck_id):
    return conn.execute(
        f"SELECT {RECEIPT} FROM loads WHERE truck_id=%s ORDER BY box", (truck_id,),
    ).fetchall()


def insert_plan(conn, truck_id, run_id, scan_version, result, actor_id):
    created = conn.execute(
        f"""INSERT INTO plans(id,truck_id,run_id,scan_version,kept,reprints,loaded,total_risk,assignments,created_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT(truck_id,scan_version,run_id) DO NOTHING RETURNING {PLAN}""",
        (uuid4(), truck_id, run_id, scan_version, result["kept"], result["reprints"], result["loaded"],
         result["total_risk"], Jsonb(result["assignments"]), actor_id),
    ).fetchone()
    if created:
        return created, True
    existing = conn.execute(
        f"SELECT {PLAN} FROM plans WHERE truck_id=%s AND scan_version=%s AND run_id=%s",
        (truck_id, scan_version, run_id),
    ).fetchone()
    return existing, False


def latest_plan(conn, truck_id):
    return conn.execute(
        f"SELECT {PLAN} FROM plans WHERE truck_id=%s ORDER BY created_at DESC, id DESC LIMIT 1",
        (truck_id,),
    ).fetchone()


def plan_by_id(conn, plan_id):
    return conn.execute(f"SELECT {PLAN} FROM plans WHERE id=%s", (plan_id,)).fetchone()


def load_by_receipt(conn, truck_id, key):
    return conn.execute(
        f"SELECT {RECEIPT} FROM loads WHERE truck_id=%s AND receipt_key=%s", (truck_id, key),
    ).fetchone()


def load_by_box(conn, truck_id, box):
    return conn.execute(f"SELECT {RECEIPT} FROM loads WHERE truck_id=%s AND box=%s", (truck_id, box)).fetchone()


def insert_load(conn, truck_id, box, assignment, plan, receipt_key, actor_id):
    return conn.execute(
        f"""INSERT INTO loads(truck_id,box,code,risk,plan_id,scan_version,receipt_key,loaded_by)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING {RECEIPT}""",
        (truck_id, box, assignment["code"], assignment["risk"], plan["id"], plan["scan_version"],
         receipt_key, actor_id),
    ).fetchone()


def list_loads(conn, truck_id, limit, offset):
    return conn.execute(
        f"SELECT {RECEIPT} FROM loads WHERE truck_id=%s ORDER BY loaded_at DESC, box LIMIT %s OFFSET %s",
        (truck_id, limit, offset),
    ).fetchall()


def stats(conn, truck_id):
    return conn.execute(
        """SELECT (SELECT count(DISTINCT box) FROM scans WHERE truck_id=%s) AS scanned_boxes,
                  (SELECT count(*) FROM loads WHERE truck_id=%s) AS loaded_boxes""",
        (truck_id, truck_id),
    ).fetchone()
