"""Verify two synthetic turns in LangSmith. Sharing is an explicit opt-in."""
import argparse
import os
import re
import time
from uuid import uuid4

from app.domain import Turn
from app.main import configured_desk
from app.seed import SAMPLE


class SimulatedOutage:
    def extract(self, text):
        raise TimeoutError("Injected provider timeout for the failure demonstration")


def invoke(desk, run, uid, n, value):
    event = Turn(event_id=uuid4(), kind="text" if n else "key", value=value, version=n)
    return event.event_id, desk.turn(run, uid, event)


def verified_run(client, event_id, expects_failure):
    """Wait for ingestion, then check the exact root run and its children."""
    from langsmith.utils import LangSmithNotFoundError

    for _ in range(12):
        try:
            run = client.read_run(event_id, load_child_runs=True)
            if run.end_time and (run.child_runs or []):
                break
        except LangSmithNotFoundError:
            pass
        time.sleep(2)
    else:
        raise RuntimeError(f"Could not verify trace {event_id} in LangSmith")
    if str(run.trace_id) != str(event_id) or bool(run.error) != expects_failure:
        raise RuntimeError("Unexpected trace status. No links shared.")
    if run.inputs["event"]["event_id"] != str(event_id):
        raise RuntimeError("Mismatched synthetic event")
    stack = [run]
    secrets = [os.environ[name] for name in ("GOOGLE_API_KEY", "LANGSMITH_API_KEY")]
    while stack:
        current = stack.pop()
        if any(key in str(current.dict()) for key in secrets):
            raise RuntimeError("A credential appeared in a trace. Sharing stopped.")
        stack.extend(current.child_runs or [])
    return run


def exercise(desk):
    run = desk.new()
    invoke(desk, run, "V01", 0, "1")
    success_id, success = invoke(desk, run, "V01", 1, SAMPLE["V01"][1][1])
    if success["status"] != "confirmed" or success["details"].get("slot") != "09":
        raise RuntimeError(f"Hindi confirmation failed ({success['status']}, {success['reason']}).")
    print("Hindi detail turn confirmed at 09 IST", success_id)
    invoke(desk, run, "V02", 0, "1")
    _, quote = invoke(desk, run, "V02", 1, "What is the inspection fee?")
    if quote.get("source") != "P01" or "299" not in quote["reply"]:
        raise RuntimeError(f"FAQ check failed ({quote['status']}, {quote['reason']}).")
    print("English question grounded in source P01")
    invoke(desk, run, "V04", 0, "1")
    original = desk.workflow.model
    try:
        desk.workflow.model = SimulatedOutage()
        failure_id, failure = invoke(desk, run, "V04", 1, "Water leak, near City Park, 11 to 1 pm")
    finally:
        desk.workflow.model = original
    stored = desk.get(run)
    held = next(v for v in stored["visits"] if v["id"] == "V04")
    if not (failure["handoff"] and "failed" in failure["reason"]
            and held["window"] == "11" and held["status"] == "review" and not stored["unsynced"]):
        raise RuntimeError("Injected failure did not leave a durable hold and handoff")
    print("Injected timeout routed to review. Original 11 IST hold retained", failure_id)
    return success_id, failure_id


def main(share):
    if (os.getenv("DESK_MODE") != "live" or not os.getenv("LANGSMITH_API_KEY")
            or os.getenv("LANGSMITH_TRACING", "").lower() != "true"):
        raise SystemExit("Set live mode, LANGSMITH_TRACING=true and the credentials first.")
    from langchain_core.tracers.langchain import wait_for_all_tracers
    from langsmith import Client

    endpoint = os.getenv("LANGSMITH_ENDPOINT", "").rstrip("/")
    web_url = endpoint.replace("api.smith.langchain.com", "smith.langchain.com")
    client = Client(web_url=web_url or None)
    # Check the workspace before consuming model quota. Never print project data.
    try:
        next(iter(client.list_projects(limit=1)), None)
    except Exception as exc:
        status = re.search(r"\b(?:400|401|403|404|429|5\d\d)\b", str(exc))
        detail = "HTTP " + status[0] if status else type(exc).__name__
        raise SystemExit(f"LangSmith access failed ({detail}). "
                         "Check the region, workspace and access permissions.") from None
    print("LangSmith workspace accessible.")
    desk = configured_desk()
    try:
        ok, failed = exercise(desk)
    finally:
        wait_for_all_tracers()
        desk.engine.dispose()
        desk.collection.database.client.close()
    verified_run(client, ok, False)
    verified_run(client, failed, True)
    print("Verified both completed traces in LangSmith.")
    if share:
        for label, uid in (("Confirmation", ok), ("Injected timeout", failed)):
            link = client.share_run(uid)
            if not client.read_run_shared_link(uid):
                raise RuntimeError(f"Could not verify the {label} link.")
            print(label, link)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--share", action="store_true",
                        help="Anyone with the links can inspect these two synthetic traces.")
    main(parser.parse_args().share)
