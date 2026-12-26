const $ = id => document.getElementById(id);
const esc = str => String(str ?? "").replaceAll("&","&amp;").replaceAll("<","&lt;")
  .replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
const paths = {
  phone:"M5 3h4l2 5-3 2q1.8 4 6 6l2-3 5 2v4q0 2-3 2C10 20 4 14 3 6q0-3 2-3Z",
  clock:"M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
  calendar:"M4 5h16v16H4zM8 3v4m8-4v4M4 10h16m-12 4h2m3 0h2m-7 3h2",
  send:"m3 3 18 9-18 9 3-9zM6 12h15", play:"M6 4v16l14-8z",
  check:"M8 12l3 3 5-6M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0",
  next:"m9 6 6 6-6 6", refresh:"M3 11a9 9 0 1 1 3 8M3 4v7h7",
  hand:"M15 20v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2m11-13a4 4 0 1 1-8 0 4 4 0 1 1 8 0M19 6v6m0 4v1",
  user:"M14 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0M3 21v-2a6 6 0 0 1 6-5h2a6 6 0 0 1 6 5v2m2-14v6m-3-3h6"
};
const icon = key => `<svg aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[key]}"/></svg>`;
const statuses = {
  pending:["Pending","gray"], confirmed:["Confirmed","mint"], cancelled:["Cancelled","gray"],
  review:["Review","amber"], urgent:["Urgent","red"], collecting:["In progress","blue"],
  clarify:["Clarify","purple"], retry:["Retry","amber"], no_answer:["No answer","amber"],
  opted_out:["Opted out","gray"], held:["Held","amber"], waiting:["Waiting","gray"],
  accepted:["Accepted","mint"], declined:["Declined","gray"]
};
function badge(status) {
  const [label, tone] = statuses[status];
  return `<span class="badge ${tone}">${label}</span>`;
}
const button = (id,label,style="") => `<button class="${style}" data-do="${id}">${label}</button>`;
let data, run = new URL(location.href).searchParams.get("run"), page = "Visits", selected = "V01";
let filter = "All visits", busy = false;
const needsHuman = v => v.stage === "review";
const team = id => data.techs.find(t=>t.id===id)?.name || "Unassigned";
const time = key => data.windows[key] || "Released";
function notice(text="", error=false){
  $("notice").textContent = text;
  $("notice").className = error ? "error" : "";
}
async function api(path, body) {
  const response = await fetch("/api/"+path, body===undefined ? {cache:"no-store"} : {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(body)
  });
  if(!response.ok) {
    const msg = await response.json().catch(()=>({}));
    throw Error(typeof msg.detail==="string"?msg.detail:"Check your input and try again.");
  }
  return response.json();
}
async function load(){
  data = await api("desk" + (run?"?run="+encodeURIComponent(run):""));
  run = data.run;
  history.replaceState({}, "", "?run="+run);
  paint();
}
function stats(){
  const all = data.visits;
  const counts = [
    ["calendar","blue",all.filter(v=>v.window).length,"Reserved slots"],
    ["check","mint",all.filter(v=>v.status==="confirmed").length,"Confirmed"],
    ["hand","amber",all.filter(needsHuman).length,"Human review"],
    ["user","purple",data.queue.filter(w=>w.status==="waiting").length,"Waiting list"]
  ];
  return counts.map(([name,tone,n,label])=>`<div class="stat">
    <span class="symbol ${tone}">${icon(name)}</span><div><strong>${n}</strong><small>${label}</small></div></div>`).join("");
}
function who(v){
  const color=["mint","blue","purple","amber","mint"][Number(v.id.slice(1))%5];
  return `<div class="who"><span class="avatar ${color}">${esc(v.name.split(" ").map(n=>n[0]).join(""))}</span>
    <div><b>${esc(v.name)}</b><small>${esc(v.appliance)}</small></div></div>`;
}
function list(){
  const review = page==="Review";
  let rows = data.visits.filter(v=>review ? needsHuman(v) :
    filter==="All visits" || (filter==="Needs reply" && ["menu","details","move","withdrawn"].includes(v.stage)) ||
    (filter==="Ready" && v.status==="confirmed") || (filter==="On hold" && v.window && v.status!=="confirmed"));
  if(review) rows.sort((a,b)=>Number(b.status==="urgent")-Number(a.status==="urgent"));
  const v = rows.find(x=>x.id===selected) || rows[0];
  selected = v?.id;
  const options = ["All visits","Needs reply","Ready","On hold"].map(o=>`<option ${filter===o?"selected":""}>${o}</option>`).join("");
  const entries = rows.map(r=>button("visit-"+r.id, `${who(r)}<div>${time(r.window)}<br>
    <small>${esc(team(r.tech))}</small></div>${badge(r.status)}${icon("next")}`,
    "listrow "+(r===v?"current":""))).join("");
  return `<article class="panel"><div class="section between"><h2>${review?"Review queue":"Visit queue"} <small>· ${rows.length}</small></h2>
    ${review?"<small>Urgent first</small>":`<select aria-label="Filter visits" id="filter">${options}</select>`}</div>
    <div class="listrow labels"><span>Customer</span><span>Time slot</span><span>Status</span></div>
    ${entries||'<div class="empty">No matching visits.</div>'}</article>
    ${v?panel(v):'<div class="empty panel">No cases to display here.</div>'}`;
}
function panel(v){
  const history = v.history.map(e=>{
    const label = ["resolve","release","hold"].includes(e.request.kind) ? "Dispatcher" : "Customer";
    const text = e.request.kind==="key" ? "Pressed "+e.request.value : e.request.value || "No answer";
    return `<div class="speaker right">${label}</div><div class="bubble customer">${esc(text)}</div>
      <div class="speaker">Agent ${esc(e.result.source || "")}</div><div class="bubble">${esc(e.result.reply)}</div>`;
  }).join("");
  const review = needsHuman(v), closed = v.stage==="closed";
  const last = v.history.at(-1)?.result;
  let controls=closed && v.status==="confirmed" && !v.do_not_call ?
    `<div class="action"><details><summary>Record a later customer reply</summary>
      <form class="reply" id="reply"><textarea id="text" aria-label="Later customer reply" placeholder="Customer correction or opt-out" rows="2" maxlength="600" required></textarea>
      <button class="primary" aria-label="Send correction">${icon("send")}</button></form></details></div>` : "";
  if(!closed){
    const choices = `<div class="choices">${["Confirm","Cancel","Reschedule"].map((label,i)=>button("key-"+(i+1),`<b>${i+1}</b> ${label}`)).join("")}</div>`;
    const hint = review ? "Verified details or a review note" : "Type a reply in English or Hindi…";
    controls = `<div class="action">
      ${review?`<p class="secondary">Record the human decision. Resolve using verified problem, landmark and time. Hold or cancel with a note.</p>`:
        `${choices}<div class="between">${button("miss","No answer","flat")}${button("key-7","Press 7 · invalid key","flat")}</div>`}
      <form class="reply" id="reply">
      <textarea id="text" aria-label="${hint}" placeholder="${hint}" maxlength="600" rows="2" required></textarea>
      <button class="primary" aria-label="${review?"Resolve":"Send reply"}">${review?"Resolve":icon("send")}</button></form>
      ${review?`<div class="pills">${button("hold","Keep on hold")}${button("release","Verify cancellation")}</div>`:
      `<div class="pills">${Object.keys(data.windows).sort().map(k=>button("slot-"+k,time(k))).join("")}</div>`}
    </div>`;
  }
  return `<aside class="panel rail" id="call">
    <div class="between callhead">${who(v)}${badge(v.status)}</div>
    <div class="details"><div><small>Reservation · ${v.id}</small><span>${time(v.window)}</span></div>
      <div><small>Technician</small><span>${esc(team(v.tech))}</span></div></div>
    <div class="section between"><h2>${review?"Human review":closed?"Call summary":"Call simulator"}</h2>
      <small>${v.do_not_call?"Calls suppressed":"Text simulation"}</small></div>
    <div class="transcript" id="conversation">${v.id.startsWith("V")?`<div class="speaker">Agent</div><div class="bubble">${esc(data.greeting)}</div>`:""}${history}</div>
    ${controls}
    <div class="response"><div class="reason">Decision</div><p>${esc(v.reason)}</p>
      ${last?.replacement?button("visit-"+last.replacement,"View replacement "+last.replacement,"flat"):""}
      ${last?`<details><summary>View structured data</summary><pre>${esc(JSON.stringify(last,null,2))}</pre></details>`:""}
    </div></aside>`;
}
function schedule(){
  let grid = "<div>Time · IST</div>"+data.techs.map(t=>`<div><b>${esc(t.name)}</b></div>`).join("");
  for(const k of ["09","11","14","16"]){
    grid+=`<div>${time(k)}</div>`;
    for(const t of data.techs){
      const v = data.visits.find(x=>x.tech===t.id && x.window===k);
      grid += v?button("visit-"+v.id,`${esc(v.name)} ${badge(v.status)}`):
        '<div class="secondary">Open</div>';
    }
  }
  const waiting = data.queue.map(w=>`<div class="waitrow"><b>${esc(w.name)}</b><span>${esc(w.appliance)}</span>
    <span>${time(w.window)}</span>${badge(w.status)}</div>`).join("");
  return `<article class="panel schedule"><div class="section between"><h2>Technician schedule</h2>
    <small>Only confirmed visits are ready for dispatch.</small></div>
    <div class="grid">${grid}</div></article><article class="panel schedule">
    <div class="section"><h2>Waiting list</h2><small>Offers follow queue order and match the released window.</small></div>${waiting}</article>`;
}
function paint(){
  $("date").innerHTML=icon("calendar")+" "+new Date(data.day+"T12:00:00").toLocaleDateString("en-GB",{weekday:"long",day:"numeric",month:"long",year:"numeric"});
  const tomorrow = new Date(Date.now()+86400000).toLocaleDateString("sv-SE",{timeZone:"Asia/Kolkata"});
  $("title").textContent=page==="Visits"?(data.day===tomorrow?"Tomorrow’s visits":"Scheduled visits"):page==="Schedule"?"Schedule":"Human review";
  $("mode").textContent=data.mode==="Gemini"?"Gemini · LangGraph":data.graph?"Rules · LangGraph":"Offline simulation";
  $("mode").className=data.mode==="Gemini"?"live":"";
  $("tabs").innerHTML=["Visits","Schedule","Review"].map(t=>button("tab-"+t,t,t===page?"on":"")).join("");
  $("stats").innerHTML=stats();
  $("tools").innerHTML=button("new",icon("refresh")+"New day")+button("batch",icon("play")+"Run sample day","primary");
  $("board").innerHTML=page==="Schedule"?schedule():list();
  $("store").innerHTML=data.storage==="sqlite"?"SQLite · Local data":("PostgreSQL · MongoDB "+(data.unsynced?button("sync",data.unsynced+" pending · Retry"):"synced"));
  if($("conversation")) $("conversation").scrollTop=$("conversation").scrollHeight;
  if($("filter")) $("filter").onchange=e=>{filter=e.target.value;paint()};
  if($("reply")){
    $("reply").onsubmit=e=>{e.preventDefault();post(needsHuman(data.visits.find(v=>v.id===selected))?"resolve":"text",$("text").value)};
    $("text").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("reply").requestSubmit()}};
  }
}
async function perform(fn){
  if(busy)return;
  busy=true;
  notice();
  document.querySelectorAll("main button,nav button,select").forEach(b=>b.disabled=true);
  try{await fn()}catch(e){
    try{await load()}catch{}
    notice(e.message,true);
  }finally{
    busy=false;
    document.querySelectorAll("main button,nav button,select").forEach(b=>b.disabled=false);
  }
}
function turn(uid,version,kind,value){
  const body={kind,value,version,event_id:crypto.randomUUID()};
  const send=()=>api("runs/"+run+"/visits/"+uid+"/turn",body);
  return send().catch(e=>{if(e instanceof TypeError)return send();throw e});
}
function post(kind,value=""){
  const v=data.visits.find(v=>v.id===selected);
  if(["hold","release","resolve","text"].includes(kind)&&!value.trim()){notice("Enter a note or verified reply first.",true);return}
  perform(async()=>{
    const result=await turn(v.id,v.version,kind,value);
    await load();
    if(result.replacement)notice("Slot refilled by "+result.replacement+" after acceptance.");
    else if(page==="Review"&&!result.handoff)notice("Review saved for "+v.name+".");
  });
}
async function batch(){
  const pending=data.visits.filter(v=>v.version===0 && data.sample[v.id]);
  if(!pending.length){notice("Every call has started. Use New day for another sample run.");return}
  for(const [i,v] of pending.entries()){
    notice("Simulating call "+(i+1)+" of "+pending.length+" · "+v.name);
    let version=v.version;
    for(const [kind,value] of data.sample[v.id]){
      const result=await turn(v.id,version++,kind,value);
      if(result.handoff||result.stage==="closed")break;
    }
  }
  await load();
  notice("Processed "+pending.length+" untouched visits. Existing conversations were preserved.");
}
document.addEventListener("click",e=>{
  const action=e.target.closest("[data-do]")?.dataset.do;
  if(!action || busy)return;
  const [key,arg]=action.split("-");
  notice();
  if(key==="batch")return perform(batch);
  if(key==="new"){$("fresh").returnValue="";return $("fresh").showModal()}
  if(key==="sync")return perform(async()=>{await api("sync",{});await load()});
  if(key==="key")return post("key",arg);
  if(key==="miss")return post("no_answer");
  if(key==="release"||key==="hold"){
    if(key==="release"&&!confirm("Has the dispatcher verified cancellation with the customer? This will release the slot."))return;
    return post(key,$("text").value);
  }
  if(key==="slot"){
    const t=$("text");t.value+=(t.value?", ":"")+time(arg);t.focus();return;
  }
  if(key==="tab"){page=arg;filter="All visits";selected=null}
  if(key==="visit"){selected=arg;if(page==="Schedule"||arg.startsWith("W"))page="Visits";filter="All visits"}
  paint();
  if(key==="visit"&&matchMedia("(max-width:860px)").matches)$("call").scrollIntoView();
});
$("fresh").onclose=()=>{if($("fresh").returnValue==="new")perform(async()=>{
  run=(await api("runs",{})).run;page="Visits";filter="All visits";selected=null;await load();
})};
perform(load);
