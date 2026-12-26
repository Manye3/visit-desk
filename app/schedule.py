"""Capacity decisions run inside the same transaction as the triggering response."""
from uuid import uuid4

from sqlalchemy import select

from .domain import WINDOWS
from .storage import by_id, customers, one, record, slots, technicians, visits, waiting


def available(conn, run, exclude):
    taken = set(conn.execute(select(slots.c.window, slots.c.tech).where(
        slots.c.run == run, slots.c.id != exclude)).tuples())
    team = conn.scalars(select(technicians.c.id).where(
        technicians.c.run == run).order_by(technicians.c.id)).all()
    return {w: [t for t in team if (w, t) not in taken] for w in WINDOWS}


def refill(conn, run, old):
    # Only an actual release triggers a refill. Do not consume unrelated open windows.
    q = select(waiting).where(waiting.c.run == run, waiting.c.status == "waiting",
                              waiting.c.window == old["window"]).order_by(waiting.c.id)
    for row in conn.execute(q).mappings().all():
        uid = row["id"]
        if one(conn, customers, run, uid)["do_not_call"]:
            continue
        status = "accepted" if row["accepts"] else "declined"
        conn.execute(waiting.update().where(by_id(waiting, run, uid)).values(status=status))
        reason = f"Waiting customer {status} {WINDOWS[old['window']]} with {old['tech']}."
        if row["accepts"]:
            conn.execute(visits.insert().values(run=run, id=uid, appliance=row["appliance"],
                         status="confirmed", stage="closed", details=row["details"],
                         reason=reason, version=1))
            conn.execute(slots.insert().values(run=run, id=uid, tech=old["tech"],
                                                window=old["window"]))
        record(conn, run, uid, str(uuid4()), {"kind": "waiting_offer", "value": status},
               {"status": "confirmed" if row["accepts"] else "declined",
                "reason": reason, "handoff": False, "details": row["details"],
                "reply": "Your visit is confirmed." if row["accepts"] else "Offer declined."})
        if row["accepts"]:
            return uid
    return None


def apply_booking(conn, visit, outcome):
    """Never release an existing slot while the replacement is still uncertain."""
    run, uid = visit["run"], visit["id"]
    old = one(conn, slots, run, uid)
    where = by_id(slots, run, uid)
    if outcome["status"] == "cancelled":
        conn.execute(slots.delete().where(where))
    elif outcome["status"] == "confirmed":
        window = outcome["details"]["slot"]
        if window == old["window"]:
            return
        free = available(conn, run, uid)[window]
        if not free:
            outcome.update(status="review", stage="review", handoff=True,
                           reason="Slot was taken before confirmation. Original hold retained.",
                           reply="That time just filled. A dispatcher will review your request.")
            return
        tech = old["tech"] if old["tech"] in free else free[0]
        conn.execute(slots.update().where(where).values(window=window, tech=tech))
    else:
        return
    outcome["replacement"] = refill(conn, run, old)
