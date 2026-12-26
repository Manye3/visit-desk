// Run inside mongosh with the repair_desk database selected.
const last = db.calls.find().sort({at:-1}).limit(1).toArray()[0];
if (!last) throw Error("Run a sample day first.");
printjson(last);
// History of actual handoffs. A resolved visit may have earlier handoff events.
db.calls.find({run:last.run, handoff:true},
  {visit:1, priority:1, reason:1, at:1, _id:0}).sort({at:1}).forEach(x => printjson(x));
