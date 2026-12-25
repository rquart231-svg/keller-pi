"use strict";
/* Reiter "Pi": Zustand des Keller-Pi (Temperatur, Auslastung, Speicher, Dienste, Fehler).
   Daten: /api/pi, jede Minute vom Host-Watchdog in den Arbeitsspeicher geschrieben (ops/pi-status.py). */
(function(){
const q=s=>document.querySelector(s);
const f=(v,d=0)=>v==null||isNaN(v)?"–":(+v).toLocaleString("de-DE",{maximumFractionDigits:d,minimumFractionDigits:d});
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const hm=t=>new Date(t*1000).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
const dt=t=>{const d=new Date(t*1000),h=new Date();const same=d.toDateString()==h.toDateString();
  return same?"heute "+hm(t):d.toLocaleDateString("de-DE",{weekday:"short",day:"2-digit",month:"2-digit"})+" "+hm(t)};
const dur=s=>s<3600?Math.round(s/60)+" min":s<86400?Math.floor(s/3600)+" h "+Math.round(s%3600/60)+" min":Math.floor(s/86400)+" Tage "+Math.floor(s%86400/3600)+" h";
// Ampel je Kennzahl: [gelb ab, rot ab]
const LIM={temp:[70,80],cpu:[70,90],mem:[80,92],load:[3,4],disk:[80,90]};
const lvl=(k,v)=>v==null?"":v>=LIM[k][1]?"lbad":v>=LIM[k][0]?"lwarn":"lok";
const NAMES={temp:["🌡️","Temperatur","°C",1],cpu:["⚙️","CPU","%",0],mem:["📊","Arbeitsspeicher","%",0],load:["⏩","Last (1 min)","",2]};

function tile(i,label,val,unit,cls,sub){return `<div class="wt pit ${cls||""}"><span class="i">${i}</span><b>${val}<small>${unit}</small></b><span>${label}${sub?`<br>${sub}`:""}</span></div>`}

function spark(H,k,col){ // Stundenmittel der letzten 24 h als Linie
  H=(H||[]).filter(h=>h[k]!=null);if(!H||H.length<2)return `<p class="small" style="margin:4px 0 0">Verlauf erscheint nach der ersten vollen Stunde.</p>`;
  const W=320,Ht=60,v=H.map(h=>h[k]),lo=Math.min(...v),hi=Math.max(...v),r=hi-lo||1;
  const x=i=>i*(W-2)/(H.length-1)+1,y=x2=>Ht-6-(x2-lo)/r*(Ht-14);
  const pts=v.map((a,i)=>`${x(i).toFixed(1)},${y(a).toFixed(1)}`).join(" ");
  return `<svg viewBox="0 0 ${W} ${Ht}" class="pisp" preserveAspectRatio="none" role="img" aria-label="${NAMES[k][1]} letzte 24 Stunden">
    <polyline points="${pts}" fill="none" stroke="${col}" stroke-width="2" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></svg>
    <div class="pisx"><span>${hm(H[0].t)}</span><span>${f(lo,NAMES[k][3])}–${f(hi,NAMES[k][3])} ${NAMES[k][2]}</span><span>${hm(H[H.length-1].t)}</span></div>`}

function dayRows(d,label){if(!d)return"";
  return `<tr><th colspan="4" class="pid">${label}</th></tr>`+Object.keys(NAMES).filter(k=>d[k]).map(k=>{const s=d[k],n=NAMES[k];
    return `<tr><td>${n[0]} ${n[1]}${n[2]?` <small>${n[2]}</small>`:""}</td>
      <td class="${lvl(k,s.avg)}">${f(s.avg,n[3])}</td><td>${f(s.min,n[3])}<small class="pit2">${hm(s.min_ts)}</small></td><td class="${lvl(k,s.max)}">${f(s.max,n[3])}<small class="pit2">${hm(s.max_ts)}</small></td></tr>`}).join("")}
const SVC={homeassistant:"Home Assistant",mariadb:"Datenbank",victoriametrics:"Langzeitspeicher",collector:"Sammler",web:"Dashboard",caddy:"Webserver",mosquitto:"MQTT",go2rtc:"Kamera",stimme:"Stimme"};
const sname=n=>{const b=n.replace(/^keller-pi[-_]/,"").replace(/[-_]\d+$/,"");return SVC[b]||b}

function warnings(d){const n=d.now,w=[];
  if(d.age_s>180)w.push(["rot","Keine frischen Werte seit "+dur(d.age_s),"Der Watchdog läuft nicht. Auf dem Pi: systemctl status keller-watchdog.timer"]);
  if(n.temp>=80)w.push(["rot",`Pi sehr heiß (${f(n.temp,1)} °C)`,"Ab 85 °C bremst der Pi stark. Lüfter oder Gehäuse prüfen."]);
  else if(n.temp>=70)w.push(["gelb",`Pi warm (${f(n.temp,1)} °C)`,"Noch unkritisch, ein aktiver Lüfter würde helfen."]);
  const t=n.throttled;
  if(t&&t.now.length)w.push(["rot","Jetzt: "+t.now.join(", "),t.now.includes("Unterspannung")?"Netzteil oder Kabel prüfen (offizielles 27-W-Netzteil).":"Der Pi drosselt gerade wegen Hitze."]);
  else if(t&&t.since_boot.length)w.push(["gelb","Seit dem Start einmal: "+t.since_boot.join(", "),"Ist vorbei, kann aber wiederkommen. Tritt das öfter auf, Netzteil bzw. Kühlung prüfen."]);
  for(const[k,x]of Object.entries(n.disks||{}))if(x.pct>=LIM.disk[0])w.push([x.pct>=LIM.disk[1]?"rot":"gelb",`${k=="ssd"?"SSD":"Medienplatte"} ${f(x.pct)} % voll`,`Noch ${f(x.free_gb,1)} GB frei.`]);
  if(n.mem>=LIM.mem[0])w.push(["gelb",`Arbeitsspeicher knapp (${f(n.mem)} %)`,"Ein Dienst braucht ungewöhnlich viel, siehe Dienste."]);
  const bad=(d.containers||[]).filter(c=>c.state!="running"&&c.state!="exited"||c.health=="unhealthy");
  if(bad.length)w.push(["rot","Dienst gestört: "+bad.map(c=>c.name).join(", "),"Die Selbstheilung startet ihn neu. Bleibt es so, bitte melden."]);
  if(n.reboot_required)w.push(["info","Neustart nach Update empfohlen","Ein Sicherheitsupdate wird erst nach einem Neustart aktiv."]);
  return w}

// Täglicher Datencheck (web/datencheck.py): Ergebnis des letzten geprüften Tages und Verlauf der letzten 14 Tage
const dd=s=>s.slice(8,10)+"."+s.slice(5,7)+".";
function dataCard(c){
  if(!c)return `<div class="card" id="pi-data"><h2>Datencheck</h2><p class="muted" style="margin:0">Ergebnis gerade nicht abrufbar.</p></div>`;
  const L=c.last;
  if(!L)return `<div class="card" id="pi-data"><h2>Datencheck</h2><p class="muted" style="margin:0">Der erste Lauf steht noch aus.</p></div>`;
  const old=c.age_h>54?`<div class="warn rot"><span class="b"></span><div>Der Datencheck läuft nicht mehr<span class="todo">Letzter geprüfter Tag: ${dd(L.day)}</span></div></div>`:"";
  const A=(c.alerts||[]).filter(a=>!L.findings.some(x=>x.id==a.id));   // Rotes von nachgeholten Tagen
  const F=L.findings.concat(A).map(x=>`<div class="warn ${x.level=="rot"?"rot":"gelb"}"><span class="b"></span><div>${e(x.text)}<span class="since">${dd(x.day)}</span></div></div>`).join("");
  return `<div class="card" id="pi-data"><h2>Datencheck <span class="go" style="font-size:12px">für ${dd(L.day)}</span></h2>
    ${old}${F||(L.count?`<div class="okline">✓ ${L.count} Prüfungen, nichts Auffälliges</div>`:"")}
    <div class="pitab"><table><thead><tr><th>Tag</th><th>Falsch</th><th>Auffällig</th></tr></thead><tbody>
    ${c.history.slice(-7).reverse().map(h=>`<tr><td>${dd(h.day)}</td><td class="${h.rot?"lbad":"lok"}">${h.rot}</td><td class="${h.gelb?"lwarn":"lok"}">${h.gelb}</td></tr>`
      +(h.day==L.day||!h.findings?.length?"":`<tr><td colspan="3" class="pidc">${h.findings.slice(0,4).map(x=>`<div class="${x.level=="rot"?"lbad":"lwarn"}">${x.day!=h.day?dd(x.day)+" ":""}${e(x.text)}</div>`).join("")}${h.findings.length>4?`<div>und ${h.findings.length-4} weitere</div>`:""}</td></tr>`)).join("")}
    </tbody></table></div><p class="small" style="margin:8px 0 0">Jeden Morgen: Lücken, unmögliche Werte, Sprünge, hängende Messung, SMARD gegen Energy-Charts. Strommarkt einen Tag später.</p></div>`}

window.renderPi=async function(){
  const el=q("#v-pi");let d;
  const dc=await fetch("api/datencheck").then(r=>r.ok?r.json():null).catch(()=>null);
  try{d=await fetch("api/pi").then(r=>r.json())}catch(x){d={ok:false,reason:"Pi nicht erreichbar"}}
  if(!d.ok){el.innerHTML=`<div class="card"><p class="muted" style="margin:0">${e(d.reason)}</p></div>`;return}
  const n=d.now,W=warnings(d),T=new Date(),Y=new Date(Date.now()-864e5);
  const key=x=>x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0");
  const days=d.days||{},disk=n.disks||{};
  const cont=(d.containers||[]);const running=cont.filter(c=>c.state=="running").length;
  const html=`
  <div class="card" id="pi-now"><h2>Jetzt <span class="go" style="font-size:12px">Stand ${hm(n.ts)}</span></h2>
    ${W.length?W.map(([c,t,s])=>`<div class="warn ${c}"><span class="b"></span><div>${e(t)}<span class="todo">${e(s)}</span></div></div>`).join(""):`<div class="okline">✓ Alles in Ordnung</div>`}
    <div class="wtemps pigrid">
      ${tile("🌡️","Temperatur",f(n.temp,1),"°C",lvl("temp",n.temp),n.fan_rpm!=null?`Lüfter ${f(n.fan_rpm)} U/min`:"ohne Lüfter")}
      ${tile("⚙️","CPU",f(n.cpu),"%",lvl("cpu",n.cpu),`${n.cores} Kerne · ${f(n.freq_mhz)} MHz`)}
      ${tile("📊","Arbeitsspeicher",f(n.mem),"%",lvl("mem",n.mem),`${f(n.mem_avail_gb,1)} von ${f(n.mem_total_gb,0)} GB frei`)}
      ${tile("📋","SSD",f(disk.ssd?.pct),"%",disk.ssd?lvl("disk",disk.ssd.pct):"",disk.ssd?`${f(disk.ssd.free_gb,0)} GB frei`:"")}
      ${disk.medien?tile("📐","Medienplatte",f(disk.medien.pct),"%",lvl("disk",disk.medien.pct),`${f(disk.medien.free_gb,0)} GB frei`):""}
      ${tile("🔌","Netzteil",f(n.volt,2),"V",n.volt==null?"":n.volt<4.8?"lbad":n.volt<4.95?"lwarn":"lok","soll ≈ 5,1 V")}
      ${tile("⏩","Läuft seit",dur(n.uptime_s).replace(/ \d+ (min|h)$/,""),"",n.uptime_s<3600?"lwarn":"",`Last ${f(n.load,2)}`)}
    </div></div>
  <div class="card" id="pi-days"><h2>Tageswerte</h2>
    <div class="pitab"><table><thead><tr><th></th><th>Ø</th><th>Min</th><th>Max</th></tr></thead>
    <tbody>${dayRows(days[key(T)],"Heute")}${dayRows(days[key(Y)],"Gestern")}</tbody></table></div>
    <p class="small" style="margin:8px 0 0">Aus Minutenwerten, nur im Arbeitsspeicher. Nach einem Neustart des Pi beginnt die Zählung neu.</p></div>
  <div class="card" id="pi-24"><h2>Letzte 24 Stunden <span class="go" style="font-size:12px">Stundenmittel</span></h2>
    <div class="pisg"><div><div class="lvl">🌡️ Temperatur</div>${spark(d.hours,"temp","var(--loss)")}</div>
    <div><div class="lvl">⚙️ CPU</div>${spark(d.hours,"cpu","var(--load)")}</div>
    <div><div class="lvl">📊 Arbeitsspeicher</div>${spark(d.hours,"mem","var(--grid)")}</div></div></div>
  ${dataCard(dc)}
  <div class="card" id="pi-svc"><h2>Dienste <span class="go" style="font-size:12px">${running} von ${cont.length} laufen</span></h2>
    <div class="pitab"><table><thead><tr><th>Dienst</th><th>Zustand</th><th>RAM</th><th>CPU</th><th title="Neustarts">↻</th></tr></thead><tbody>
    ${cont.map(c=>{const st=c.health=="unhealthy"?["lbad","gestört"]:c.state=="running"?["lok",c.health=="starting"?"startet":"läuft"]:c.state=="exited"?["","gestoppt"]:["lbad",c.state];
      return `<tr><td title="${e(c.name)}">${e(sname(c.name))}</td><td class="${st[0]}">${st[1]}</td><td>${e((c.mem||"–").replace("MiB"," MB").replace("GiB"," GB"))}</td><td>${c.cpu!=null?f(c.cpu,1)+" %":"–"}</td><td class="${c.restarts?"lwarn":""}">${c.restarts}</td></tr>`}).join("")}
    </tbody></table></div><p class="small" style="margin:8px 0 0">Alle 5 Minuten aktualisiert. Neustarts zählen seit dem letzten Anlegen des Dienstes.</p></div>
  <div class="card" id="pi-err"><h2>Fehlermeldungen <span class="go" style="font-size:12px">letzte 24 h</span></h2>
    ${(d.errors||[]).length?d.errors.map(g=>`<div class="warn gelb"><span class="b"></span><div><b>${e(g.source)}</b> · ${g.count}× <span class="since">zuletzt ${dt(g.last)}</span><span class="todo pimsg">${e(g.msg)}</span></div></div>`).join("")
      :`<div class="okline">✓ Keine Fehler im Systemprotokoll</div>`}</div>
  <div class="card" id="pi-wd"><h2>Selbstheilung <span class="go" style="font-size:12px">letzte 7 Tage</span></h2>
    ${(d.watchdog||[]).length?d.watchdog.map(a=>`<div class="warn info"><span class="b"></span><div>${e(a.msg)}<span class="since">${dt(a.ts)}</span></div></div>`).join("")
      :`<div class="okline">✓ Musste nicht eingreifen</div>`}</div>
  <p class="small" style="text-align:center;margin:4px 0 16px">${e(n.model)} · Kernel ${e(n.kernel)}</p>`;
  (typeof morph=="function"?morph(el,html):el.innerHTML=html)};
})();
