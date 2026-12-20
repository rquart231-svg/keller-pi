// Akku-Steuerung: Reiter Details -> Regeln und Kachel "Akku" auf der Seite Schalten.
// Daten: GET api/control (Regeln, Soll, Ist, Status). Knöpfe: POST api/control/gridcharge, .../stop.
(function(){
const MODE={aus:["Aus","muted"],anzeigen:["Nur anzeigen","gelb"],aktiv:["Aktiv","gruen"]};
const tt=t=>t?new Date(t*1000).toLocaleString("de-DE",{day:"2-digit",month:"2-digit",hour:"2-digit",minute:"2-digit"}):"–";
const hm=v=>String(Math.floor(v/100)).padStart(2,"0")+":"+String(v%100).padStart(2,"0");
const REGN={130:"Netzladen",166:"Reserve Fenster 1–6",172:"Netz-Haken Fenster 1–6"};
async function get(){return api("control")}

function statusHtml(d){
  const m=MODE[d.mode]||[d.mode,""],s=d.soll||{},st=d.status||{},ist=d.ist||{},g=d.grid||{};
  const slots=(ist.fenster||[]).map((f,i)=>`<tr><td>${i+1}</td><td>${hm(f.start)}</td><td>${f.soc==null?"–":f.soc+" %"}</td><td>${f.netz?"ja":"nein"}</td></tr>`).join("");
  const plan=(st.plan||[]).map(p=>`${REGN[p.addr]||p.addr}: ${p.values.join(", ")}`).join("<br>");
  return `<div class="card"><h2>Stand jetzt</h2>
   <div class="row2"><span>Steuerung</span><b>${m[0]}</b></div>
   <div class="row2"><span>Soll-Reserve</span><b>${s.pct!=null?s.pct+" %":"–"}</b></div>
   <p class="small" style="margin:2px 0 8px">${esc(s.why||"noch nicht berechnet")}${s.until?" (bis "+tt(s.until)+")":""}</p>
   <div class="row2"><span>Akku</span><b>${ist.soc!=null?fmt(ist.soc,0)+" %":"–"}</b></div>
   <div class="row2"><span>Netzladen am WR</span><b>${ist.netzladen==null?"–":ist.netzladen?"an":"aus"}</b></div>
   ${g.active?`<div class="row2"><span>Knopf Netzladen</span><b>aktiv, Ziel ${g.target} %${g.until?" bis "+tt(g.until):""}</b></div>`:""}
   <table class="t" style="margin-top:8px"><tr><th>Fenster</th><th>ab</th><th>Reserve</th><th>Netz</th></tr>${slots}</table>
   ${plan?`<p class="small" style="margin:8px 0 0"><b>${d.mode=="aktiv"?"Wird geschrieben":"Würde schreiben"}:</b><br>${plan}</p>`:`<p class="small" style="margin:8px 0 0">Wechselrichter entspricht dem Soll.</p>`}
   ${st.last_write?`<p class="small" style="margin:4px 0 0">Zuletzt geschrieben: ${tt(st.last_write.t)} · ${esc(st.last_write.why||"")}</p>`:""}
   ${st.blocked?`<p class="small" style="margin:4px 0 0;color:var(--red)">⛔ ${esc(st.blocked)}</p>`:""}
   <p class="small" style="margin:4px 0 0">Schreibvorgänge heute: ${st.writes||0} von ${d.cfg?d.cfg.max_writes_day:"–"}</p></div>`;
}

window.rulesHtml=async function(){
  let d;try{d=await get()}catch(e){return'<div class="card"><p class="muted" style="margin:0">Regeln nicht abrufbar.</p></div>'}
  const secs=d.rules.map(r=>`<div class="card"><h2>${esc(r.title)}</h2>
    ${r.table?`<table class="t"><tr>${r.table.map(x=>`<th>${x[0]}</th>`).join("")}</tr><tr>${r.table.map(x=>`<td style="text-align:center">${x[1].replace(" %","")}</td>`).join("")}</tr></table><p class="small" style="margin:4px 0 8px">Werte in %</p>`:""}
    <ul style="margin:0;padding-left:18px">${r.items.map(i=>`<li style="margin:4px 0">${esc(i)}</li>`).join("")}</ul></div>`).join("");
  return `<p class="intro">Alle Regeln, nach denen der Akku gesteuert wird. Die Zahlen kommen direkt aus der Konfiguration und vom Wechselrichter, sie stimmen also immer mit dem überein, was das System wirklich tut.</p>${statusHtml(d)}${secs}`;
};

async function akkuCard(){
  const box=document.getElementById("v-switch");if(!box)return;
  let d;try{d=await get()}catch(e){return}
  const g=d.grid||{},on=g.active,akt=d.mode=="aktiv";
  const html=`<div class="card" id="akku-ctl"><h2>🔋 Akku</h2>
    <div class="row2"><span>Ladestand</span><b>${d.ist.soc!=null?fmt(d.ist.soc,0)+" %":"–"}</b></div>
    <div class="row2"><span>Reserve jetzt</span><b>${d.soll&&d.soll.pct!=null?d.soll.pct+" %":"–"}</b></div>
    <p class="small" style="margin:4px 0 10px">${on?`Netzladen läuft: Ziel ${g.target} %${g.until?", spätestens bis "+tt(g.until):""}.`:"Der Akku lädt nur mit Sonne."}
    ${akt?"":"<br><b>Steuerung steht auf „Nur anzeigen“: Die Knöpfe werden vorgemerkt, am Wechselrichter ändert sich nichts.</b>"}</p>
    ${on?`<button class="btn" data-stop>Netzladen stoppen</button>`
       :`<div style="display:flex;gap:8px;flex-wrap:wrap">${(d.cfg.grid_targets||[]).filter(t=>t<=(d.cfg.grid_max_normal_pct||80)||(d.soll&&d.soll.rule=="unwetter")).map(t=>`<button class="btn" data-t="${t}">Mit Netz laden auf ${t} %</button>`).join("")}</div>
         <p class="small" style="margin:6px 0 0">Lädt höchstens bis zum Ende des laufenden Zeitfensters (max. 4 h). Über ${d.cfg.grid_max_normal_pct||80} % nur bei Unwetterwarnung. Regeln: Details → Regeln.</p>`}</div>`;
  const old=document.getElementById("akku-ctl");
  if(old)old.outerHTML=html;else box.insertAdjacentHTML("afterbegin",html);
  const c=document.getElementById("akku-ctl");
  c.querySelectorAll("[data-t]").forEach(b=>b.onclick=async()=>{
    if(!confirm(`Akku jetzt mit Netzstrom auf ${b.dataset.t} % laden?`))return;
    await fetch("api/control/gridcharge",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({target:+b.dataset.t})});akkuCard()});
  const s=c.querySelector("[data-stop]");if(s)s.onclick=async()=>{await fetch("api/control/gridcharge/stop",{method:"POST"});akkuCard()};
}
// Startseite: Kachel "Akku-Reserve" (Balken mit Reserve-Markierung + Satz, wie sie gehalten wird)
let CTL=null,CTL_T=0;
async function ctl(){if(!CTL||Date.now()-CTL_T>60e3){try{CTL=await get();CTL_T=Date.now();window.KP_RESERVE=CTL.soll&&CTL.soll.pct}catch(e){}}return CTL}
function reserveCard(d){
  const soc=d.ist.soc,r=d.soll&&d.soll.pct,cap=(typeof CFG!="undefined"&&CFG&&CFG.battery&&CFG.battery.capacity_kwh)||20.48;
  if(soc==null||r==null)return"";
  const wr=(d.ist.fenster||[]).map(f=>f.soc),same=wr.every(x=>x==r),g=d.grid||{},net=d.ist.netzladen;
  const below=soc<r-0.5,kwh=Math.max(0,(r-soc)/100*cap);
  let line;
  if(g.active)line=`Netzladen per Knopf läuft: Ziel ${g.target} %.`;
  else if(below)line=`Der Akku liegt unter der Reserve. Er gibt nichts ans Haus ab und wird nur mit Sonne aufgefüllt. Bis zur Reserve fehlen ${fmt(kwh,1)} kWh.`;
  else line=`Der Akku versorgt das Haus bis hinunter auf ${r} %. Darunter bleibt alles für Stromausfälle.`;
  return `<div class="card" id="reserve-card"><div style="display:flex;justify-content:space-between;align-items:baseline"><h2 style="margin:0">🛡️ Akku-Reserve</h2><b>${r} %</b></div>
   <div style="position:relative;height:18px;border-radius:9px;background:var(--line);margin:10px 0 4px;overflow:hidden">
     <div style="position:absolute;left:0;top:0;bottom:0;width:${Math.min(100,soc)}%;background:var(--bat)"></div>
     <div style="position:absolute;left:${r}%;top:0;bottom:0;width:3px;margin-left:-1px;background:var(--text)"></div></div>
   <div class="small" style="display:flex;justify-content:space-between"><span>Akku ${fmt(soc,0)} %</span><span>▲ Reserve ${r} %</span><span>100 %</span></div>
   <p class="small" style="margin:8px 0 0">${line}</p>
   <p class="small" style="margin:4px 0 0">${esc((d.soll&&d.soll.why)||"")} · Netzladen ${net==null?"–":net?"an":"aus"}${same?"":" · <b>am WR steht noch "+wr.join("/")+" %</b>"}</p></div>`}
// Die Kachel hat einen festen Platz (#box-reserve, rechts oben bzw. am Handy unter dem Hausbild) und wird nie mehr
// über dem Hausbild eingefügt. Letzter Inhalt aus dem Browser-Speicher erscheint sofort (kein Nachrutschen).
async function homeCard(){
  const slot=document.getElementById("box-reserve");if(!slot)return;
  if(!slot.dataset.ready){slot.dataset.ready=1;try{const c=localStorage.getItem("kp_reserve_v1");if(c)slot.innerHTML=c}catch(e){}}
  const d=await ctl();if(!d)return;
  const html=reserveCard(d);if(slot.innerHTML!==html)slot.innerHTML=html;
  try{localStorage.setItem("kp_reserve_v1",html)}catch(e){}}
document.addEventListener("kp:render",e=>{if(e.detail.view=="switch")akkuCard();if(e.detail.view=="home")homeCard()});
const st=document.createElement("style");
st.textContent=".btn{all:unset;cursor:pointer;padding:10px 14px;border-radius:12px;background:var(--card);border:1px solid var(--line);font-weight:650;font-size:14px}.btn:active{opacity:.7}";
document.head.appendChild(st);
})();
