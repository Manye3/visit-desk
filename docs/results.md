# Repair visit acceptance run

Local rules, SQLAlchemy and SQLite. The ten mock conversations use the same policy and storage service as the API.
V01 and V02 cover confirmation and cancellation. V03 through V10 exercise eight situations that can disrupt dispatch.

| Visit | Customer input | Expected | Observed | Recorded reason |
|---|---|---|---|---|
| V01 | 1 → फ्रिज ठंडा नहीं हो रहा है, मेट्रो गेट 2 के पास, सुबह 9 से 11 बजे। | confirmed | confirmed | Confirmed for 09:00–11:00 with all required details. |
| V02 | 2 | cancelled | cancelled | Customer cancelled with key 2. |
| V03 | 7 | retry | retry | Invalid key. One retry available. |
| V04 | no_answer | no_answer | no_answer | No answer. Reservation held for follow-up. |
| V05 | 1 → Actually, I will not be home | clarify | clarify | Availability withdrawn. No slot released. |
| V06 | 3 → Come sometime after lunch, maybe | clarify | clarify | An exact window is required. |
| V07 | 3 → AC leaking, near City Mall, 9 to 11 am | clarify | clarify | Requested window is full or unchanged. Original held. |
| V08 | 1 → There’s a burning smell from the washing machine | urgent | urgent | Possible hazard. Routine dispatch stopped. |
| V09 | 1 → How much will the repair cost? | review | review | The FAQ does not establish an answer. |
| V10 | Do not call me again | opted_out | opted_out | Future calls suppressed. Booking held separately. |

## Schedule after the run

| Technician | Window | Visit | Status |
|---|---|---|---|
| T1 | 09:00–11:00 | V01 | confirmed |
| T1 | 11:00–13:00 | V04 | no_answer |
| T1 | 14:00–16:00 | V07 | clarify |
| T1 | 16:00–18:00 | V10 | opted_out |
| T2 | 09:00–11:00 | W01 | confirmed |
| T2 | 11:00–13:00 | V05 | clarify |
| T2 | 14:00–16:00 | V08 | urgent |
| T3 | 09:00–11:00 | V03 | retry |
| T3 | 11:00–13:00 | V06 | clarify |
| T3 | 14:00–16:00 | V09 | review |

V02 cancelled. W01 accepted that exact vacancy. Ten unique reservations remain. Two are confirmed, eight are held. The opt-out flag is stored for V10.

Regenerate with `python -m scripts.evidence`. This report does not verify a remote model, MongoDB, PostgreSQL or LangSmith.
