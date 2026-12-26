"""Optimistic conversation versions + a short serialized booking transaction per day."""
from contextlib import contextmanager

import sqlalchemy as sa
from sqlalchemy import select

from . import storage as db
from .agents import ModelFailure, Workflow, outcome
from .domain import Conflict
from .schedule import apply_booking, available


class Desk:
    def __init__(self, url, collection=None, workflow=None):
        self.engine = sa.create_engine(url, pool_pre_ping=True)
        self.workflow = workflow or Workflow()
        self.collection = collection
        if self.engine.dialect.name == "sqlite":
            @sa.event.listens_for(self.engine, "connect")
            def setup_sqlite(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA busy_timeout=10000")
        db.meta.create_all(self.engine)

    @contextmanager
    def write(self, run=None):
        with self.engine.begin() as conn:
            if self.engine.dialect.name == "sqlite":
                conn.exec_driver_sql("BEGIN IMMEDIATE")
            elif run:
                conn.execute(select(db.runs.c.id).where(db.runs.c.id == run).with_for_update()).one()
            yield conn

    def new(self):
        with self.write() as conn:
            return db.seed(conn)

    def latest(self):
        with self.engine.connect() as conn:
            latest = conn.scalar(select(db.runs.c.id).order_by(db.runs.c.created.desc()).limit(1))
        return latest or self.new()

    def get(self, run):
        with self.engine.connect() as conn:
            if conn.dialect.name == "sqlite":
                conn.exec_driver_sql("BEGIN")
            else:
                conn.execution_options(isolation_level="REPEATABLE READ")
            data = db.snapshot(conn, run)
        data["mode"] = "Gemini" if self.workflow.model else "Rules"
        data["graph"] = self.workflow.graph is not None
        data["storage"] = self.engine.dialect.name
        data["mongo"] = self.collection is not None
        return data

    def sync(self):
        if self.collection is not None:
            db.flush(self.engine, self.collection)

    def turn(self, run, uid, event):
        request = event.model_dump(mode="json")
        key = request["event_id"]

        def replay(conn):
            table = db.events
            old = conn.execute(select(table).where(table.c.event_id == key)).mappings().first()
            if old:
                if old["run"] != run or old["visit"] != uid or old["request"] != request:
                    raise Conflict("Event ID was already used with different input.")
                return old["result"]

        with self.engine.connect() as conn:
            previous = replay(conn)
            if previous:
                return previous
            v = db.one(conn, db.visits, run, uid)
            inbound = v["status"] == "confirmed" and event.kind == "text"
            if event.version != v["version"] or (v["stage"] == "closed" and not inbound):
                raise Conflict("This visit has changed. Refresh before continuing.")
            if db.one(conn, db.customers, run, uid)["do_not_call"] and v["stage"] != "review":
                raise Conflict("Outbound contact suppressed.")
            v["window"] = db.one(conn, db.slots, run, uid)["window"]
            free = [w for w, team in available(conn, run, uid).items() if team]

        # No database locks are held while awaiting an external model.
        state = {"event": request, "visit": v, "free": free}
        try:
            final = self.workflow.invoke(state, f"{run}:{uid}")
            result = final["result"]
            if "parsed" in final:
                result["extracted"] = final["parsed"]
        except ModelFailure:
            result = outcome(state, "review", "Model failed. Slot retained for manual review.",
                             "I couldn’t verify that reply. A dispatcher will review it.",
                             priority="normal")["result"]

        with self.write(run) as conn:
            previous = replay(conn)
            if previous:
                return previous
            if db.one(conn, db.visits, run, uid)["version"] != event.version:
                raise Conflict("A newer reply arrived. Reload the visit.")
            if result.get("opt_out"):
                conn.execute(db.customers.update().where(db.by_id(db.customers, run, uid))
                             .values(do_not_call=True))
            apply_booking(conn, v, result)
            updates = {k: result[k] for k in ("stage", "details", "attempts", "status", "reason")}
            updates["version"] = event.version + 1
            conn.execute(db.visits.update().where(db.by_id(db.visits, run, uid)).values(**updates))
            db.record(conn, run, uid, key, request, result)
        self.sync()
        return result
