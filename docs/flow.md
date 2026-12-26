# From a call event to a saved reservation

Each invocation consumes one event. The database holds a separate conversation stage, version, contact preference and reservation for every visit. Human review survives a restart. A dispatcher submits a new verified event to the same visit.

```mermaid
flowchart TD
  A["Receive event"] --> B{"Already processed?"}
  B -->|Yes| C["Return stored response"]
  B -->|No| D["Calling agent"]
  D -->|Key or no answer| H["Decision agent"]
  D -->|Text or review details| E["Detail agent"]
  E -->|Question| F["FAQ retrieval"]
  F --> H
  E -->|Extracted fields| H
  E -->|Model failure| J["Manual review"]
  H -->|Unclear or urgent| J
  H -->|Hold, confirm, move or cancel| K["Recheck version and capacity"]
  J --> K
  K -->|Slot released| L["Offer to matching waitlist"]
  K -->|No release| M["Commit outcome and response"]
  L --> M
  M --> N["Upsert transcript by event ID"]
  M -->|Human decision later| A
```

The LangGraph nodes are calling, detail, FAQ, decision and handoff. The FastAPI service owns replay checks, booking transactions and projection into MongoDB. The service catches model failures outside the graph so a failed model run can be inspected separately from the successful recovery.
