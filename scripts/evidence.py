"""Regenerate the acceptance report from real application decisions."""
from pathlib import Path
from uuid import uuid4
from tempfile import TemporaryDirectory

from app.service import Desk
from app.seed import SAMPLE
from app.domain import Turn


def run_cases(desk):
    run = desk.new()
    expected = ["confirmed", "cancelled", "retry", "no_answer", "clarify", "clarify",
                "clarify", "urgent", "review", "opted_out"]
    lines = ["# Repair visit acceptance run", "",
             "Local rules, SQLAlchemy and SQLite. The ten mock conversations use the same policy and storage service as the API.",
             "V01 and V02 cover confirmation and cancellation. V03 through V10 exercise eight situations that can disrupt dispatch.", "",
             "| Visit | Customer input | Expected | Observed | Recorded reason |",
             "|---|---|---|---|---|"]
    for i,(uid, turns) in enumerate(SAMPLE.items()):
        for n,(kind, value) in enumerate(turns):
            result = desk.turn(run, uid, Turn(kind=kind, value=value, version=n, event_id=uuid4()))
        assert result["status"] == expected[i]
        inputs = " → ".join(text or kind for kind,text in turns)
        lines.append(f"| {uid} | {inputs} | {expected[i]} | {result['status']} | {result['reason']} |")
    data = desk.get(run)
    rows = [v for v in data["visits"] if v.get("tech")]
    assert len(rows) == len({(r["tech"],r["window"]) for r in rows}) == 10
    assert {r["id"] for r in rows if r["status"] == "confirmed"} == {"V01","W01"}
    assert next(v for v in rows if v["id"] == "V10")["do_not_call"]
    lines += ["", "## Schedule after the run", "",
              "| Technician | Window | Visit | Status |", "|---|---|---|---|"]
    for v in sorted(rows, key=lambda v: (v["tech"],v["window"])):
        lines.append(f"| {v['tech']} | {data['windows'][v['window']]} | {v['id']} | {v['status']} |")
    lines += ["", "V02 cancelled. W01 accepted that exact vacancy. Ten unique reservations remain. Two are confirmed, eight are held. The opt-out flag is stored for V10.",
              "", "Regenerate with `python -m scripts.evidence`. This report does not verify a remote model, MongoDB, PostgreSQL or LangSmith."]
    return "\n".join(lines)+"\n"


if __name__ == "__main__":
    with TemporaryDirectory() as path:
        desk = Desk(f"sqlite:///{path}/cases.sqlite")
        try:
            report = run_cases(desk)
            Path("docs/results.md").write_text(report, encoding="utf-8")
            print(report)
        finally:
            desk.engine.dispose()
