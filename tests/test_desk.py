from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app import storage
from app.domain import Conflict, Turn
from app.main import create_app
from app.seed import SAMPLE
from app.service import Desk


def event(version, value="", kind="key"):
    return Turn(version=version, value=value, kind=kind, event_id=uuid4())


@pytest.fixture
def desk(tmp_path):
    d = Desk(f"sqlite:///{tmp_path / 'test.sqlite'}")
    d.run = d.new()
    yield d
    d.engine.dispose()


def visit(desk, uid):
    return next(v for v in desk.get(desk.run)["visits"] if v["id"] == uid)


def send(desk, uid, text, kind="text"):
    e = event(visit(desk, uid)["version"], text, kind)
    return desk.turn(desk.run, uid, e)


def script(desk, uid):
    for kind, text in SAMPLE[uid]:
        result = send(desk, uid, text, kind)
    return result


@pytest.mark.parametrize("uid,status,reason", [
    ("V03", "retry", "Invalid key"), ("V04", "no_answer", "No answer"),
    ("V05", "clarify", "withdrawn"), ("V06", "clarify", "exact window"),
    ("V07", "clarify", "full"), ("V08", "urgent", "hazard"),
    ("V09", "review", "FAQ"), ("V10", "opted_out", "suppressed"),
])
def test_dispatch_exceptions(desk, uid, status, reason):
    before = visit(desk, uid)
    assert script(desk, uid)["status"] == status
    row = visit(desk, uid)
    assert row["window"] == before["window"] and row["tech"] == before["tech"]
    assert reason in row["reason"]
    assert len(row["history"]) == len(SAMPLE[uid])
    assert row["history"][-1]["result"]["handoff"] == (uid in {"V04", "V08", "V09", "V10"})


def test_sample_day_and_replacement(desk):
    for uid in SAMPLE:
        script(desk, uid)
    rows = desk.get(desk.run)["visits"]
    assert len(rows) == 11
    assert len({(v["tech"], v["window"]) for v in rows if "window" in v}) == 10
    assert "window" not in visit(desk, "V02")
    assert visit(desk, "W01")["tech"] == "T2"
    assert visit(desk, "V01")["status"] == "confirmed"
    assert "मेट्रो" in visit(desk, "V01")["details"]["landmark"]


def test_decline_then_accept(desk):
    result = send(desk, "V04", "2", "key")
    assert result["replacement"] == "W03"
    queue = desk.get(desk.run)["queue"]
    assert [w["status"] for w in queue] == ["waiting", "declined", "accepted", "waiting"]
    assert queue[1]["history"][0]["request"]["value"] == "declined"


def test_idempotent_replay(desk):
    e = event(0, "2")
    first = desk.turn(desk.run, "V02", e)
    assert first == desk.turn(desk.run, "V02", e)
    assert len(visit(desk, "V02")["history"]) == 1
    with pytest.raises(Conflict):
        desk.turn(desk.run, "V03", e)
    with pytest.raises(Conflict):
        desk.turn(desk.run, "V02", event(0, "1"))


def test_reschedule_and_refill(desk):
    send(desk, "V02", "3", "key")
    result = send(desk, "V02", "Water leak, near City Park, 4 to 6 pm")
    assert result["status"] == "confirmed"
    assert visit(desk, "V02")["window"] == "16"
    assert visit(desk, "W01")["window"] == "09"


def test_retry_limit(desk):
    script(desk, "V03")
    assert send(desk, "V03", "8", "key")["handoff"]
    with pytest.raises(Conflict):
        send(desk, "V03", "1", "key")


def test_no_unsafe_release(desk):
    send(desk, "V02", "1", "key")
    assert send(desk, "V02", "cancel my visit")["status"] == "clarify"
    assert visit(desk, "V02")["window"] == "09"


def test_source_and_unanswerable_quote(desk):
    send(desk, "V01", "1", "key")
    fee = send(desk, "V01", "What is the inspection fee?")
    assert fee["source"] == "P01" and "299" in fee["reply"]
    assert fee["stage"] == "details"
    quote = send(desk, "V01", "Inspection fee and total repair cost?")
    assert quote["handoff"] and "299" not in quote["reply"]


def test_optout_and_urgency_persist(desk):
    result = send(desk, "V04", "Burning smell. Do not call me again.")
    assert result["priority"] == "urgent"
    another = Desk(str(desk.engine.url))
    assert next(v for v in another.get(desk.run)["visits"] if v["id"] == "V04")["do_not_call"]
    with pytest.raises(Conflict):
        another.turn(desk.run, "V04", event(1, "1"))
    another.engine.dispose()


def test_review_resolution_and_missing_fields(desk):
    script(desk, "V04")
    result = send(desk, "V04", "Water leak, near Metro Gate 3, 11 to 1 pm", "resolve")
    assert result["status"] == "confirmed"
    send(desk, "V02", "1", "key")
    first = send(desk, "V02", "Water leak, 9 to 11 am")
    assert first["status"] == "clarify" and "landmark" in first["reply"]
    assert send(desk, "V02", "Near City Park")["status"] == "confirmed"


def test_concurrent_reschedules(desk):
    # T1 is taken at 16:00. T2 is booked here, leaving only T3.
    for uid in ["V02", "V03", "V04"]:
        send(desk, uid, "3", "key")
    text = "Water leak, near Metro Gate, 4 to 6 pm"
    send(desk, "V02", text)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda uid: send(desk, uid, text), ["V03", "V04"]))
    assert sum(r["status"] == "confirmed" for r in results) == 1
    all_rows = desk.get(desk.run)["visits"]
    assert len({(v["window"], v["tech"]) for v in all_rows}) == len(all_rows)


def test_database_itself_rejects_double_booking(desk):
    with pytest.raises(IntegrityError), desk.write(desk.run) as conn:
        conn.execute(storage.slots.update().where(storage.by_id(storage.slots, desk.run, "V02"))
                     .values(tech="T1"))
    assert visit(desk, "V02")["tech"] == "T2"


def test_model_failure(desk):
    class Timeout:
        def extract(self, text):
            raise TimeoutError()
    desk.workflow.model = Timeout()
    result = script(desk, "V01")
    assert result["handoff"] and "failed" in result["reason"]
    assert visit(desk, "V01")["window"] == "09"
    assert script(desk, "V08")["priority"] == "urgent"


def test_projection_recovers(desk):
    class Sink:
        offline = True
        saved = {}

        def replace_one(self, query, doc, upsert):
            if self.offline:
                raise ConnectionError()
            self.saved[query["_id"]] = doc
    desk.collection = Sink()
    script(desk, "V02")
    assert desk.get(desk.run)["unsynced"] == 2
    desk.collection.offline = False
    desk.sync()
    desk.sync()
    assert len(desk.collection.saved) == 2
    assert desk.get(desk.run)["unsynced"] == 0


def test_api(desk):
    with TestClient(create_app(desk)) as client:
        assert client.get("/").is_success
        run = client.post("/api/runs").json()["run"]
        url = f"/api/runs/{run}/visits/V01/turn"
        assert len(client.get("/api/desk").json()["visits"]) == 10
        e = event(0, "7").model_dump(mode="json")
        assert client.post(url, json=e).json()["status"] == "retry"
        assert client.post(url, json=e).status_code == 200
        assert client.post(url, json={**e, "value": "1"}).status_code == 409
        assert client.post(url, json={}).status_code == 422


@pytest.mark.parametrize("value", ["9 to 11 pm", "2 to 4 am", "after lunch", "9:30 to 11:30"])
def test_unsupported_time_never_becomes_confirmed(desk, value):
    send(desk, "V01", "1", "key")
    decision = send(desk, "V01", "Water leak near City Park, " + value)
    assert decision["status"] == "clarify"
    assert not decision["details"].get("slot")


def test_late_correction_pauses_dispatch(desk):
    assert script(desk, "V01")["status"] == "confirmed"
    assert send(desk, "V01", "Actually I won't be at home")["status"] == "clarify"
    assert visit(desk, "V01")["window"] == "09"
    assert send(desk, "V01", "2", "key")["status"] == "cancelled"


def test_training_examples_match_runtime_schema():
    import json
    from pathlib import Path
    from app.domain import Details
    samples = Path("examples/training.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(samples) == 10
    for row in samples:
        example = json.loads(row)
        assert example["input"].strip()
        Details.model_validate(example["output"])


def test_choice_after_full_request(desk):
    script(desk, "V07")
    answer = send(desk, "V07", "16:00–18:00")
    assert answer["status"] == "confirmed"
    assert visit(desk, "V07")["window"] == "16"


def test_malformed_model_output_is_held(desk):
    class Broken:
        def extract(self, _):
            return {"slot": "03"}
    desk.workflow.model = Broken()
    assert script(desk, "V01")["status"] == "review"
    assert visit(desk, "V01")["window"] == "09"


@pytest.mark.parametrize("correction", ["tomorrow evening instead", "at 15:30", "शाम को"])
def test_time_correction_clears_stale_preference(desk, correction):
    send(desk, "V01", "1", "key")
    first = send(desk, "V01", "Water leak, 9 to 11 am")
    assert first["details"]["slot"] == "09" and first["status"] == "clarify"
    changed = send(desk, "V01", "Near City Park, " + correction)
    assert changed["status"] == "clarify" and "slot" not in changed["details"]
    assert visit(desk, "V01")["window"] == "09"
    assert send(desk, "V01", "4 to 6 pm")["status"] == "confirmed"
    assert visit(desk, "V01")["window"] == "16"


def test_model_missing_a_new_time_cannot_reuse_the_old_one(desk):
    from app.domain import Details

    class MissedTime:
        def extract(self, _):
            return Details(intent="details", landmark="Near City Park")

    send(desk, "V01", "1", "key")
    send(desk, "V01", "Water leak, 9 to 11 am")
    desk.workflow.model = MissedTime()
    result = send(desk, "V01", "Near City Park, 4 to 6 pm")
    assert result["status"] == "clarify" and "slot" not in result["details"]


@pytest.mark.parametrize("supported,source,accepted", [
    (True, "P01", True), (True, "P02", False), (False, "P01", False),
])
def test_grounded_price_uses_only_a_verified_entry(desk, supported, source, accepted):
    from types import SimpleNamespace
    from app.language import FAQ, Gemini

    class EvidencePrompt:
        def invoke(self, payload):
            assert payload["source"] == "P01" and payload["answer"] == FAQ[0]["en"]
            return SimpleNamespace(supported=supported, source=source)

    model = Gemini.__new__(Gemini)
    model.answer_prompt = EvidencePrompt()
    desk.workflow.model = model
    send(desk, "V01", "1", "key")
    answer = send(desk, "V01", "What is the inspection fee?")
    assert answer["handoff"] is not accepted
    if accepted:
        assert answer["source"] == "P01" and answer["reply"] == FAQ[0]["en"]
        assert answer["stage"] == "details"
    else:
        assert "299" not in answer["reply"]
