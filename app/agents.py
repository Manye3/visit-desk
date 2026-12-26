"""Each graph invocation consumes one event. The database persists the next stage."""
from typing import TypedDict
from uuid import UUID

from .domain import GREETING, WINDOWS, REVIEW, Conflict
from .language import flags, guard, local_extract, retrieve


class State(TypedDict, total=False):
    visit: dict
    event: dict
    free: list[str]
    parsed: dict
    answer: dict
    route: str
    result: dict


def outcome(state, status, reason, reply, *, stage=None, details=None, attempts=0, **extra):
    visit = state["visit"]
    return {"result": dict(status=status, reason=reason, reply=reply,
                stage=stage or ("review" if status in REVIEW else "closed"),
                details=visit["details"] if details is None else details,
                attempts=attempts, handoff=status in REVIEW, **extra)}


def calling(state):
    v, event = state["visit"], state["event"]
    kind, text = event["kind"], event["value"]
    if v["stage"] == "review":
        if kind not in {"resolve", "release", "hold"} or not text:
            raise Conflict("A dispatcher must resolve this case with a note or verified details.")
        if kind == "release":
            return outcome(state, "cancelled", "Dispatcher verified cancellation. " + text,
                           "Closed by dispatcher.")
        if kind == "hold":
            status = "urgent" if v["status"] == "urgent" else "held"
            return outcome(state, status, "Dispatcher retained the hold. " + text,
                           "Held without dispatch.", stage="review")
        return {"route": "detail"}
    if kind in {"resolve", "release", "hold"} or (v["stage"] == "closed" and kind != "text"):
        raise Conflict("This action is unavailable for the current visit.")
    if kind == "no_answer":
        return outcome(state, "no_answer", "No answer. Reservation held for follow-up.",
                       "Call ended without an answer.")
    if kind == "text":
        if not text:
            raise Conflict("Enter the customer's reply.")
        return {"route": "detail"}
    if kind != "key" or len(text) != 1 or text not in "0123456789*#":
        raise Conflict("Use a single keypad digit.")
    if text == "2":
        return outcome(state, "cancelled", "Customer cancelled with key 2.",
                       "Your visit has been cancelled.")
    if text in {"1", "3"}:
        move = text == "3"
        prompt = "Let’s find a new time." if move else "Thanks for confirming."
        return outcome(state, "collecting", "Requested a move." if move else "Confirmed availability.",
                       prompt + " What is wrong with the appliance? Please share a nearby landmark and a time window.",
                       stage="move" if move else "details", details={})
    if v["attempts"] >= 1:
        return outcome(state, "review", "Two invalid keys. Reservation held.",
                       "I’ll pass this to a dispatcher.")
    return outcome(state, "retry", "Invalid key. One retry available.", GREETING,
                   stage="menu", attempts=1)


def handoff(state):
    result = state["result"]
    return {"result": {**result, "handoff": True,
            "priority": "urgent" if result["status"] == "urgent" else "normal"}}


def ask(state, details, reason, prompt, stage):
    v = state["visit"]
    if v["stage"] == "review" or v["attempts"] >= 2:
        return outcome(state, "review", reason, "A dispatcher will review the missing information.",
                       details=details)
    return outcome(state, "clarify", reason, prompt, stage=stage, details=details,
                   attempts=v["attempts"] + 1)


def decision(state):
    if state.get("result"):
        return {"result": state["result"]}
    p, v = state["parsed"], state["visit"]
    intent = p["intent"]
    hi = p["language"] == "hi"
    stage = v["stage"]
    if p["urgent"]:
        return outcome(state, "urgent", "Possible hazard. Routine dispatch stopped.",
                       "सुरक्षा के लिए तुरंत मानव समीक्षा ज़रूरी है।" if hi else
                       "This needs urgent human review. Routine booking is paused.",
                       opt_out=p["opt_out"])
    if p["opt_out"]:
        return outcome(state, "opted_out", "Future calls suppressed. Booking held separately.",
                       "अब आपको कॉल नहीं करेंगे।" if hi else "We won’t call you again.", opt_out=True)
    if intent == "unavailable":
        return ask(state, {}, "Availability withdrawn. No slot released.",
                   "रद्द करने के लिए 2 या समय बदलने के लिए 3 दबाएँ।" if hi else
                   "Would you like to cancel (2) or reschedule (3)?", "withdrawn")
    if intent == "cancel":
        # A free-text interpretation alone cannot release capacity.
        return ask(state, {}, "Cancellation needs explicit confirmation.",
                   "रद्द करने के लिए 2 दबाएँ।" if hi else "Please press 2 to confirm cancellation.", "withdrawn")
    if intent == "question":
        faq = state["answer"]
        if not faq.get("answer"):
            return outcome(state, "review", "The FAQ does not establish an answer.",
                           "मुझे इसका पक्का जवाब नहीं पता। मैं इसे टीम को भेज रहा हूँ।" if hi else
                           "I don’t have a verified answer. I’ll pass the question to a person.",
                           source=None)
        if stage == "review":
            return outcome(state, "review", "FAQ answered. Review remains open.", faq["answer"],
                           source=faq["id"])
        return outcome(state, v["status"] if v["status"] != "pending" else "retry",
                       "Answered from " + faq["id"] + ". Booking unchanged.",
                       faq["answer"] + (" " + GREETING if stage == "menu" else ""),
                       stage=stage, attempts=v["attempts"], source=faq["id"])
    if stage == "closed":
        return ask(state, {}, "New information after confirmation. Dispatch paused.",
                   "Please press 1 to reconfirm, 2 to cancel or 3 to reschedule.", "withdrawn")
    if stage in {"menu", "withdrawn"}:
        return ask(state, {}, "Awaiting an explicit choice.", GREETING, stage)
    details = {**v["details"]}
    for k in ("problem", "landmark", "slot"):
        if p[k]:
            details[k] = p[k]
    if intent == "reschedule":
        stage = "move"
        if not p["slot"]:
            details.pop("slot", None)
    if p["ambiguous_time"]:
        details.pop("slot", None)
    if stage == "review" and not all(p.get(k) for k in ("problem", "landmark", "slot")):
        return outcome(state, "urgent" if v["status"] == "urgent" else "review",
                       "Resolution requires a verified problem, landmark and window.",
                       "Human review is still open.", details=details)
    options = [WINDOWS[w] for w in state["free"] if stage != "move" or w != v["window"]]
    choices = ", ".join(options)
    if not choices:
        return outcome(state, "review", "No alternative window is available.",
                       "A dispatcher will help find another time.", details=details)
    if details.get("slot") and (details["slot"] not in state["free"] or
                                (stage == "move" and details["slot"] == v["window"])):
        details.pop("slot")
        return ask(state, details, "Requested window is full or unchanged. Original held.",
                   ("दूसरा समय चुनें। " if hi else "Please choose a different time. ") + choices, stage)
    if p["ambiguous_time"] or not details.get("slot"):
        return ask(state, details, "An exact window is required.",
                   ("कृपया समय चुनें। " if hi else "Which window works? ") + choices, stage)
    missing = [name for name in ("problem", "landmark") if not details.get(name)]
    if missing:
        labels = {"landmark": "पास की पहचान", "problem": "उपकरण की समस्या"}
        prompt = ("कृपया बताएं " + " और ".join(labels[k] for k in missing)) if hi else (
            "Please provide the " + " and ".join(missing) + ".")
        return ask(state, details, "Missing " + ", ".join(missing) + ".", prompt, stage)
    if intent == "unclear":
        return outcome(state, "review", "Could not verify the latest reply.", "I’ll ask a dispatcher.")
    window = WINDOWS[details["slot"]]
    moved = details["slot"] != v["window"]
    return outcome(state, "confirmed", ("Moved to " if moved else "Confirmed for ") + window +
                   " with all required details.", ("विज़िट पक्की है। " if hi else
                   "Your visit is confirmed for ") + window + " IST.", details=details)


class ModelFailure(Exception):
    pass


class Workflow:
    def __init__(self, use_graph=False, model=None):
        self.model = model
        self.nodes = {"calling": calling, "detail": self.detail, "faq": self.faq,
                      "decision": decision, "handoff": handoff}
        self.graph = self.compile() if use_graph else None

    def detail(self, state):
        text = state["event"]["value"]
        try:
            # A known FAQ can go directly to the evidence check. This avoids
            # a redundant extraction call and preserves the current stage.
            if self.model and not any(flags(text)) and not retrieve(text):
                parsed = self.model.extract(text)
            else:
                parsed = local_extract(text)
            p = guard(text, parsed).model_dump()
        except Exception as exc:
            raise ModelFailure("Could not verify structured output") from exc
        return {"parsed": p, "route": "faq" if p["intent"] == "question" and
                not (p["urgent"] or p["opt_out"]) else "decision"}

    def faq(self, state):
        text = state["event"]["value"]
        row = retrieve(text)
        if row:
            answer = row[state["parsed"]["language"]]
            try:
                if not self.model or self.model.answer(text, row["id"], answer):
                    return {"answer": {"answer": answer, "id": row["id"]}}
            except Exception as exc:
                raise ModelFailure("FAQ verification failed") from exc
        return {"answer": {}}

    @staticmethod
    def route_call(state):
        return "decision" if "result" in state else "detail"

    @staticmethod
    def route_decision(state):
        return "handoff" if state["result"]["handoff"] else "done"

    def compile(self):
        from langgraph.graph import END, START, StateGraph
        graph = StateGraph(State)
        for name, node in self.nodes.items():
            graph.add_node(name, node)
        graph.add_edge(START, "calling")
        graph.add_conditional_edges("calling", self.route_call, ["detail", "decision"])
        graph.add_conditional_edges("detail", lambda s: s["route"], ["faq", "decision"])
        graph.add_edge("faq", "decision")
        graph.add_conditional_edges("decision", self.route_decision, {"handoff": "handoff", "done": END})
        graph.add_edge("handoff", END)
        return graph.compile()

    def invoke(self, state, thread):
        if self.graph:
            return self.graph.invoke(state, config={"run_id": UUID(state["event"]["event_id"]),
                                                   "configurable": {"thread_id": thread},
                                                   "metadata": {"thread_id": thread},
                                                   "run_name": "Repair visit turn"})
        # Offline mode uses the same nodes without a LangGraph installation.
        state.update(calling(state))
        if self.route_call(state) == "detail":
            state.update(self.detail(state))
            if state["route"] == "faq":
                state.update(self.faq(state))
        state.update(decision(state))
        if self.route_decision(state) == "handoff":
            state.update(handoff(state))
        return state
