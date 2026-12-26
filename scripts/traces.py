"""Exercise one normal model run and one deliberately injected timeout in LangGraph."""
import os
from uuid import uuid4
from app.main import configured_desk
from app.domain import Turn


class SimulatedOutage:
    def extract(self, text):
        raise TimeoutError("Injected provider timeout for the failure demonstration")


def invoke(desk, run, uid, n, value):
    event = Turn(event_id=uuid4(), kind="text" if n else "key", value=value, version=n)
    return desk.turn(run, uid, event)


if __name__ == "__main__":
    if (os.getenv("DESK_MODE") != "live" or not os.getenv("LANGSMITH_API_KEY")
            or os.getenv("LANGSMITH_TRACING", "").lower() != "true"):
        raise SystemExit("Set live mode, LANGSMITH_TRACING=true and the credentials first.")
    from langchain_core.tracers.langchain import wait_for_all_tracers
    desk = configured_desk()
    run = desk.new()
    try:
        invoke(desk, run, "V01", 0, "1")
        success = invoke(desk, run, "V01", 1, "Fridge not cooling, near Metro Gate 2, 9 to 11 am")
        assert success["status"] == "confirmed", success
        print("Successful detail turn, thread", run + ":V01")
        invoke(desk, run, "V04", 0, "1")
        desk.workflow.model = SimulatedOutage()
        failure = invoke(desk, run, "V04", 1, "Water leak, near City Park, 11 to 1 pm")
        assert failure["handoff"] and "failed" in failure["reason"], failure
        print("Injected timeout, thread", run + ":V04")
        print("Graph failed. Booking service kept the reservation and saved a handoff.")
    finally:
        wait_for_all_tracers()
        desk.engine.dispose()
        desk.collection.database.client.close()
