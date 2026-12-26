"""Opt-in test against real LangGraph, PostgreSQL and MongoDB."""
import os
from pathlib import Path
import sqlalchemy as sa
import pytest

from app.seed import SAMPLE
from app.domain import Turn
from uuid import uuid4


@pytest.mark.skipif(os.getenv("TEST_STACK") != "1", reason="Requires a running integration stack")
def test_graph_and_databases(monkeypatch):
    from app.main import configured_desk
    monkeypatch.setenv("DESK_MODE", "graph")
    desk = configured_desk()
    run = desk.new()
    try:
        outcomes = []
        for uid,script in SAMPLE.items():
            for i,(kind,value) in enumerate(script):
                event = Turn(kind=kind,value=value,version=i,event_id=uuid4())
                saved = desk.turn(run,uid,event)
                assert desk.turn(run,uid,event) == saved
            outcomes.append(saved["status"])
        assert outcomes == ["confirmed", "cancelled", "retry", "no_answer", "clarify",
                            "clarify", "clarify", "urgent", "review", "opted_out"]
        data = desk.get(run)
        assert data["graph"] and data["storage"] == "postgresql"
        assert data["unsynced"] == 0
        assert desk.collection.count_documents({"run":run}) == sum(map(len,SAMPLE.values())) + 1
        assert desk.collection.count_documents({"run":run, "priority":"urgent"}) == 1
        assert desk.collection.count_documents({"run":run, "handoff":True}) == 4
        doc = desk.collection.find_one({"run":run, "visit":"V01", "status":"confirmed"})
        assert doc["extracted"]["slot"] == "09" and doc["transcript"]["input"]["kind"] == "text"
        sql = Path("docs/schedule.sql").read_text(encoding="utf-8")
        with desk.engine.connect() as conn:
            # Limit this check to the run created by this test, even on a shared server.
            sql = sql.replace("ORDER BY created DESC LIMIT 1", "WHERE id = :run")
            scheduled = conn.execute(sa.text(sql), {"run":run}).mappings().all()
        assert len(scheduled) == len({(v["technician"],v["start_hour_ist"]) for v in scheduled}) == 10
        assert {v["id"] for v in data["visits"] if v["status"]=="confirmed"} == {"V01","W01"}
    finally:
        desk.engine.dispose()
        desk.collection.database.client.close()
