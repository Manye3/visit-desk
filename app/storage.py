"""Relational source of truth and an idempotent MongoDB projection."""
import logging
from datetime import datetime, timedelta
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy import Column as C, Integer, String, Boolean, JSON, Table, select

from .domain import IST, WINDOWS
from .seed import CUSTOMERS, TECHS, WAITING

meta = sa.MetaData()
runs = Table("runs", meta, C("id", String, primary_key=True),
             C("service_date", sa.Date, nullable=False), C("created", String, nullable=False))


def identity():
    return [C("run", String, sa.ForeignKey("runs.id"), primary_key=True),
            C("id", String, primary_key=True)]


customers = Table("customers", meta, *identity(), C("name", String, nullable=False),
                  C("do_not_call", Boolean, nullable=False, default=False))
technicians = Table("technicians", meta, *identity(), C("name", String, nullable=False))
visits = Table(
    "visits", meta, *identity(), C("appliance", String, nullable=False),
    C("status", String, nullable=False), C("stage", String, nullable=False, default="menu"),
    C("details", JSON, nullable=False, default=dict), C("reason", String, nullable=False),
    C("version", Integer, nullable=False, default=0),
    C("attempts", Integer, nullable=False, default=0),
    sa.ForeignKeyConstraint(["run", "id"], ["customers.run", "customers.id"]),
)
# A visit ID is the customer ID within a mock day. Only active holds and bookings live here.
slots = Table(
    "reservations", meta, *identity(), C("tech", String, nullable=False),
    C("window", String, nullable=False),
    sa.CheckConstraint("\"window\" IN ('09','11','14','16')"),
    sa.ForeignKeyConstraint(["run", "id"], ["visits.run", "visits.id"]),
    sa.ForeignKeyConstraint(["run", "tech"], ["technicians.run", "technicians.id"]),
    sa.UniqueConstraint("run", "tech", "window", name="single_owner"),
)
waiting = Table(
    "waiting_list", meta, *identity(), C("window", String, nullable=False),
    C("appliance", String, nullable=False), C("details", JSON, nullable=False),
    C("accepts", Boolean, nullable=False), C("status", String, nullable=False, default="waiting"),
    sa.ForeignKeyConstraint(["run", "id"], ["customers.run", "customers.id"]),
)
events = Table(
    "call_responses", meta, C("event_id", String, primary_key=True),
    C("run", String, nullable=False), C("visit", String, nullable=False),
    C("ts", String, nullable=False), C("request", JSON, nullable=False),
    C("result", JSON, nullable=False),
    C("synced", Boolean, nullable=False, default=False),
    sa.ForeignKeyConstraint(["run", "visit"], ["customers.run", "customers.id"]),
)


def by_id(table, run, uid):
    return (table.c.run == run) & (table.c.id == uid)


def one(conn, table, run, uid):
    row = conn.execute(select(table).where(by_id(table, run, uid))).mappings().first()
    if not row:
        raise KeyError(uid)
    return dict(row)


def seed(conn):
    now = datetime.now(IST)
    run = uuid4().hex
    conn.execute(runs.insert().values(id=run, service_date=now.date() + timedelta(days=1),
                                      created=now.isoformat()))
    for i, name in enumerate(TECHS):
        conn.execute(technicians.insert().values(run=run, id=f"T{i+1}", name=name))
    for i, (name, appliance) in enumerate(CUSTOMERS):
        uid = f"V{i+1:02}"
        conn.execute(customers.insert().values(run=run, id=uid, name=name))
        conn.execute(visits.insert().values(run=run, id=uid, appliance=appliance,
                     status="pending", reason="Awaiting customer confirmation."))
        conn.execute(slots.insert().values(run=run, id=uid, tech=f"T{i%3+1}",
                                            window=list(WINDOWS)[i//3]))
    for i, (name, appliance, window, problem, landmark, accepts) in enumerate(WAITING):
        uid = f"W{i+1:02}"
        conn.execute(customers.insert().values(run=run, id=uid, name=name))
        conn.execute(waiting.insert().values(run=run, id=uid, appliance=appliance,
                     window=window, accepts=accepts,
                     details=dict(problem=problem, landmark=landmark, slot=window)))
    return run


def record(conn, run, uid, event_id, request, result):
    conn.execute(events.insert().values(event_id=event_id, run=run, visit=uid,
                 ts=datetime.now(IST).isoformat(), request=request, result=result))


def project(conn, collection):
    """Retry unsent events on startup, after a turn or on explicit retry."""
    if collection is None:
        return
    rows = conn.execute(select(events).where(events.c.synced.is_(False))
                        .order_by(events.c.ts).limit(100)).mappings().all()
    for row in rows:
        doc = {"_id": row["event_id"], "run": row["run"], "visit": row["visit"],
               "at": row["ts"], "transcript": {"input": row["request"],
               "reply": row["result"]["reply"]}, **row["result"]}
        collection.replace_one({"_id": doc["_id"]}, doc, upsert=True)
        conn.execute(events.update().where(events.c.event_id == doc["_id"]).values(synced=True))


def flush(engine, collection):
    try:
        with engine.begin() as conn:
            project(conn, collection)
    except Exception:
        # A failed projection never rolls back the already committed booking.
        logging.exception("Transcript sync deferred. The event remains in call_responses.")


def snapshot(conn, run):
    day = conn.execute(select(runs).where(runs.c.id == run)).mappings().one_or_none()
    if not day:
        raise KeyError(run)

    def rows(table):
        q = select(table).where(table.c.run == run).order_by(table.c.id)
        return {r["id"]: dict(r) for r in conn.execute(q).mappings()}

    people, bookings, active, queue = map(rows, [customers, visits, slots, waiting])
    for uid, visit in bookings.items():
        visit.update(people[uid])
        visit.update(active.get(uid, {}))
        visit["history"] = []
    for uid, wait in queue.items():
        wait.update(people[uid])
        wait.pop("accepts")
    pending = 0
    for row in conn.execute(select(events).where(events.c.run == run)
                            .order_by(events.c.ts, events.c.event_id)).mappings():
        pending += int(not row["synced"])
        target = bookings.get(row["visit"], queue.get(row["visit"]))
        target.setdefault("history", []).append(dict(row))
    return dict(day=day["service_date"], run=run, visits=list(bookings.values()),
                techs=list(rows(technicians).values()), queue=list(queue.values()),
                unsynced=pending, windows=WINDOWS)
