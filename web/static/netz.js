"use strict";
/* Reiter "Stromnetz": Grenzflüsse Deutschlands je Nachbarland und woraus der importierte Strom besteht.
   Daten: /api/grid/flows (Energy-Charts/ENTSO-E, 15 min, 45–60 min Verzug). Karte = vereinfachte Skizze. */
(function(){
const q=s=>document.querySelector(s);
const f=(v,d=0)=>v==null||isNaN(v)?"–":(+v).toLocaleString("de-DE",{maximumFractionDigits:d,minimumFractionDigits:d});
const e=s=>String(s??"").replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const hm=t=>new Date(t*1000).toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit",timeZone:"Europe/Berlin"});
const HF=new Intl.DateTimeFormat("en-GB",{hour:"2-digit",hourCycle:"h23",timeZone:"Europe/Berlin"});
const hourOf=t=>parseInt(HF.format(new Date(t*1000)),10)%24;
const gwh=mwh=>!mwh?"–":Math.abs(mwh)>=10000?f(mwh/1000)+" GWh":f(mwh/1000,1)+" GWh";
const num=mwh=>!mwh?"–":f(mwh/1000,Math.abs(mwh)>=10000?0:1);
const tons=t=>t>=1e6?f(t/1e6,2)+" Mio. t":t>=1e4?f(t/1000)+" Tsd. t":f(t)+" t";
const pct=(a,b)=>b?Math.round(100*a/b):0;
const isoD=d=>d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
const FLAG={fr:"🇫🇷",pl:"🇵🇱",cz:"🇨🇿",at:"🇦🇹",ch:"🇨🇭",nl:"🇳🇱",be:"🇧🇪",dk:"🇩🇰",se:"🇸🇪",no:"🇳🇴",lu:"🇱🇺"};
// Karte: Länge/Breite -> SVG. Deutschland stark vereinfacht, Nachbarn als Punkte, Pfeil bis zur Grenze.
const DE=[[7.0,53.6],[8.6,53.9],[8.9,54.9],[9.9,54.8],[11.0,54.4],[12.4,54.4],[13.8,54.6],[14.2,53.9],[14.4,53.3],[14.6,52.6],[14.7,51.6],[15.0,51.1],
  [14.3,50.9],[13.0,50.4],[12.1,50.3],[12.5,49.7],[13.8,48.8],[13.0,48.3],[12.9,47.6],[11.0,47.4],[10.2,47.3],[9.6,47.6],[8.6,47.6],[7.6,47.6],
  [7.5,48.1],[8.2,49.0],[6.4,49.5],[6.4,50.3],[6.0,50.8],[6.1,51.4],[6.0,51.9],[6.8,52.1],[7.1,52.6],[7.0,53.3]];
const PT={dk:[[9.6,56.1],[9.4,54.85]],se:[[14.2,56.0],[13.3,54.55]],no:[[7.6,56.9],[8.7,54.2]],nl:[[5.0,52.5],[6.75,52.3]],be:[[4.5,50.6],[6.15,50.6]],
  lu:[[5.3,49.6],[6.35,49.8]],fr:[[4.9,48.4],[7.5,48.6]],ch:[[8.2,46.6],[8.4,47.65]],at:[[13.9,47.0],[12.4,47.7]],cz:[[15.4,49.6],[13.1,50.25]],pl:[[16.6,52.3],[14.65,52.4]]};
const X=lo=>((lo-3.6)*0.63*60).toFixed(1),Y=la=>((57.6-la)*60).toFixed(1);
const W=Math.round((17.4-3.6)*0.63*60),H=Math.round((57.6-45.9)*60);
let N={per:"today",data:null,key:null,t:0};
const PERS=[["today","Heute"],["yday","Gestern"],["d7","7 Tage"],["d30","30 Tage"]];

function range(p){const t=new Date(),y=new Date(t-864e5);
  if(p=="yday")return[isoD(y),isoD(y)];if(p=="d7")return[isoD(new Date(t-6*864e5)),isoD(t)];if(p=="d30")return[isoD(new Date(t-29*864e5)),isoD(t)];return[isoD(t),isoD(t)]}

function catColor(name){const c=(N.data&&N.data.cats||[]).find(x=>x.name==name);return c?c.color:"#999"}

function map(d){const now=d.now||{},fl=now.flows||{};const rows=Object.fromEntries(d.countries.map(r=>[r.cc,r]));
  const mx=Math.max(500,...Object.values(fl).map(Math.abs));
  let s=`<svg viewBox="0 0 ${W} ${H}" class="nmap" role="img" aria-label="Karte der Stromflüsse an Deutschlands Grenzen">
    <defs><marker id="nah" viewBox="0 0 10 10" refX="6" refY="5" markerWidth="3.2" markerHeight="3.2" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="context-stroke"/></marker></defs>
    <polygon points="${DE.map(p=>X(p[0])+","+Y(p[1])).join(" ")}" class="nde"/>
    <text x="${X(10.3)}" y="${Y(51.2)}" class="ndel">Deutschland</text>`;
  if(now.sum!=null)s+=`<text x="${X(10.3)}" y="${+Y(51.2)+22}" class="ndes">${now.sum>0?"Import":"Export"} ${f(Math.abs(now.sum)/1000,1)} GW</text>`;
  for(const cc in PT){const [[lo,la],[blo,bla]]=PT[cc],v=fl[cc],r=rows[cc]||{},own=r.own||{};
    const col=v>0?catColor(own.top):"var(--dim)",w=v==null?0:1.5+9*Math.abs(v)/mx;
    if(v!=null&&Math.abs(v)>=20){const a=v>0?[lo,la,blo,bla]:[blo,bla,lo,la];
      // Pfeil etwas vor dem Ziel enden lassen, damit die Spitze sichtbar bleibt
      const ax=+X(a[0]),ay=+Y(a[1]),bx=+X(a[2]),by=+Y(a[3]),k=v>0?.86:.78,ex=ax+(bx-ax)*k,ey=ay+(by-ay)*k,sx=ax+(bx-ax)*(v>0?.18:.04),sy=ay+(by-ay)*(v>0?.18:.04);
      s+=`<line x1="${sx.toFixed(1)}" y1="${sy.toFixed(1)}" x2="${ex.toFixed(1)}" y2="${ey.toFixed(1)}" stroke="${col}" stroke-width="${w.toFixed(1)}" stroke-linecap="round" marker-end="url(#nah)" ${v>0?"":'stroke-dasharray="1 0" opacity=".55"'}/>`}
    s+=`<g class="npt"><circle cx="${X(lo)}" cy="${Y(la)}" r="19" fill="${catColor(own.top)}" opacity=".9"/><text x="${X(lo)}" y="${+Y(la)+5}" class="ncc">${cc.toUpperCase()}</text>
      <text x="${X(lo)}" y="${+Y(la)+37}" class="nval">${v==null?"–":(v>0?"+":"−")+f(Math.abs(v)/1000,1)+" GW"}</text></g>`}
  s+=`</svg>`;
  const used=[...new Set(d.countries.map(r=>r.own&&r.own.top).filter(Boolean))];
  s+=`<div class="nleg">${used.map(c=>`<span><i style="background:${catColor(c)}"></i>${e(c)}</span>`).join("")}<span><i class="nexp"></i>Export</span></div>
    <p class="small" style="margin:4px 0 0">Kreisfarbe = größte Stromquelle des Landes. Pfeil nach Deutschland = Import, Dicke = Leistung.${now.t?` Stand ${hm(now.t)} Uhr (ENTSO-E meldet mit rund einer Stunde Verzug).`:""}</p>`;
  return s}

function summary(d){const t=d.total,imp=t.imp||0;
  const bar=Object.entries(d.mix_imp||{}).filter(([,v])=>v>0).map(([k,v])=>`<i style="width:${100*v/imp}%;background:${catColor(k)}" title="${e(k)} ${pct(v,imp)} %"></i>`).join("");
  const lbl=Object.entries(d.mix_imp||{}).filter(([,v])=>pct(v,imp)>=3).map(([k,v])=>`<span><i style="background:${catColor(k)}"></i>${e(k)} ${pct(v,imp)} %</span>`).join("");
  return `<div class="nkpi">
     <div><b>${gwh(t.imp)}</b><span>Import</span></div><div><b>${gwh(t.exp)}</b><span>Export</span></div>
     <div><b style="color:${t.net>0?"var(--red)":"var(--green)"}">${t.net>0?"+":"−"}${gwh(Math.abs(t.net))}</b><span>Saldo (${t.net>0?"Netto-Import":"Netto-Export"})</span></div></div>
   ${imp?`<h3 class="nh3">Woraus der importierte Strom bestand</h3><div class="nbar">${bar}</div><div class="nleg">${lbl}</div>
   <div class="row2"><span>☢️ Kernkraft aus dem Ausland</span><b>${gwh(t.nuclear)} · ${pct(t.nuclear,imp)} %</b></div>
   <div class="row2"><span>🏭 Kohlestrom aus dem Ausland</span><b>${gwh(t.coal)} · ${pct(t.coal,imp)} %</b></div>
   <div class="row2"><span>🔥 Gas aus dem Ausland</span><b>${gwh(t.gas)} · ${pct(t.gas,imp)} %</b></div>
   <div class="row2"><span>🌬️ Wind + Solar aus dem Ausland</span><b>${gwh(t.ws)} · ${pct(t.ws,imp)} %</b></div>
   <div class="row2"><span>CO₂ des importierten Stroms · Ø ${f(t.g_kwh)} g/kWh</span><b style="white-space:nowrap">${tons(t.co2_t)}</b></div>`:`<p class="muted">Kein Import im Zeitraum.</p>`}`}

function table(d){const r=d.countries.filter(x=>x.imp||x.exp);if(!r.length)return"";
  return `<table class="t"><tr><th>Land</th><th>Import<br>GWh</th><th>Export<br>GWh</th><th>Kern</th><th>Kohle</th><th>g CO₂<br>/kWh</th></tr>
   ${r.map(x=>`<tr><td>${FLAG[x.cc]||""} ${e(x.name)}${x.mix=="richtwert"?" <span class='small'>*</span>":""}</td><td>${num(x.imp)}</td><td>${num(x.exp)}</td>
     <td>${x.imp?pct(x.nuclear,x.imp)+" %":"–"}</td><td>${x.imp?pct(x.coal,x.imp)+" %":"–"}</td><td>${f(x.own&&x.own.g_kwh)}</td></tr>`).join("")}</table>
   <p class="small">Kern/Kohle = Anteil am Strom, den wir aus dem Land bekommen haben. g/kWh = CO₂ im Strommix des Landes.${r.some(x=>x.mix=="richtwert")?" * Strommix des Landes noch nicht geladen, Richtwert 2024.":""}</p>`}

function hours(d){const h=d.hours||[];if(h.length<2)return"";
  const v=h.map(x=>x.sum??0),mx=Math.max(500,...v.map(Math.abs)),Wd=innerWidth<600?340:640,Hd=innerWidth<600?150:170,mid=(Hd-14)/2,bw=Wd/24;
  const bars=h.map(x=>{const s=x.sum??0,hh=hourOf(x.t),y=s>0?mid-(s/mx)*(mid-6):mid,ht=Math.abs(s)/mx*(mid-6);
    return `<rect x="${(hh*bw+1).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${Math.max(.5,ht).toFixed(1)}" rx="1.5" fill="${s>0?"var(--red)":"var(--green)"}"><title>${hh} Uhr: ${s>0?"Import":"Export"} ${f(Math.abs(s)/1000,1)} GW</title></rect>`}).join("");
  return `<div class="card"><h2>Saldo je Stunde</h2>
   <svg viewBox="0 0 ${Wd} ${Hd}" class="nhours" role="img" aria-label="Import und Export je Stunde"><line x1="0" x2="${Wd}" y1="${mid}" y2="${mid}" stroke="var(--line)"/>${bars}
   ${[0,6,12,18].map(x=>`<text x="${x*bw+1}" y="${Hd-1}" class="nax">${x} Uhr</text>`).join("")}<text x="${Wd}" y="10" class="nax" text-anchor="end">+${f(mx/1000,1)} GW Import</text><text x="${Wd}" y="${Hd-12}" class="nax" text-anchor="end">Export</text></svg></div>`}

async function load(){const [a,b]=range(N.per),key=a+b;
  if(N.key==key&&Date.now()-N.t<5*60e3)return;
  N.data=await api(`grid/flows?start=${a}&end=${b}`);N.key=key;N.t=Date.now()}

window.renderNetz=async function(force){const v=q("#v-netz");if(!v)return;
  if(!N.data)v.innerHTML=`<div class="card"><span class="muted">Lade Grenzflüsse…</span></div>`;
  try{if(force)N.t=0;await load()}catch(err){v.innerHTML=`<div class="card"><p class="muted">Grenzflüsse nicht verfügbar (${e(err.message)}).</p></div>`;return}
  const d=N.data;if(view!="netz")return;
  const none=!d.days_with_data;
  v.innerHTML=`<div class="ncol"><div class="card"><h2>Stromflüsse an den Grenzen · jetzt</h2>${map(d)}</div>
   <div class="card tap nlink" data-nmix><h2>🌍 Strommix und Dunkelflauten <span class="go">›</span></h2><p class="muted" style="margin:0">Deutschland je Stunde, CO₂, alle Dunkelflauten seit 2015 mit Import in dieser Zeit.</p></div></div>
   <div class="ncol"><div class="chips nper">${PERS.map(([k,l])=>`<button class="chip ${k==N.per?"act":""}" data-np="${k}">${l}</button>`).join("")}</div>
   <div class="card"><h2>Import und Export · ${d.start==d.end?new Date(d.start+"T12:00").toLocaleDateString("de-DE",{weekday:"long",day:"numeric",month:"long"}):`${new Date(d.start+"T12:00").toLocaleDateString("de-DE")} bis ${new Date(d.end+"T12:00").toLocaleDateString("de-DE")}`}</h2>
     ${none?`<p class="muted">Für diesen Zeitraum sind noch keine Grenzflüsse gespeichert. Der Pi sammelt sie seit dem Einspielen alle 15 Minuten.</p>`:summary(d)+(d.days_with_data<d.days?`<p class="small">Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.</p>`:"")}</div>
   ${none?"":`<div class="card"><h2>Je Nachbarland</h2>${table(d)}</div>`}
   ${d.start==d.end?hours(d):""}
   <p class="note">Quelle: Energy-Charts (Fraunhofer ISE) mit Daten der ENTSO-E, physikalische Flüsse je Grenze. Vereinfachung: Strom aus einem Land hat dessen Tagesmix; Durchleitung (z. B. französischer Strom über die Schweiz) wird nicht verfolgt. CO₂: direkte Emissionen (UBA-Näherung), wie auf der Strommix-Seite.</p></div>`;
  v.querySelectorAll("[data-np]").forEach(b=>b.onclick=()=>{N.per=b.dataset.np;N.data=null;renderNetz()});
  v.querySelector("[data-nmix]").onclick=()=>openPage("mix");
};
// Zeitraum-Zahlen für die Dunkelflauten-Liste (index.html, lowsDetail)
window.netzImportHtml=async function(from,to){
  const d=await api(`grid/flows?start=${from}&end=${to}`),t=d.total;
  if(!d.days_with_data)return `<p class="muted">Für diesen Zeitraum sind noch keine Grenzflüsse geladen.</p>`;
  const top=d.countries.filter(x=>x.net>0).slice(0,4).map(x=>`${FLAG[x.cc]||""} ${e(x.name)} ${gwh(x.net)}`).join(", ");
  return `<div class="row2"><span>Importiert / exportiert</span><b>${gwh(t.imp)} / ${gwh(t.exp)}</b></div>
    <div class="row2"><span><b>Saldo</b></span><b style="color:${t.net>0?"var(--red)":"var(--green)"}">${t.net>0?"Netto-Import ":"Netto-Export "}${gwh(Math.abs(t.net))}</b></div>
    <div class="row2"><span>☢️ davon Kernkraft aus dem Ausland</span><b>${gwh(t.nuclear)} · ${pct(t.nuclear,t.imp)} %</b></div>
    <div class="row2"><span>🏭 davon Kohlestrom aus dem Ausland</span><b>${gwh(t.coal)} · ${pct(t.coal,t.imp)} %</b></div>
    ${top?`<p class="small">Größte Netto-Lieferanten: ${top}.</p>`:""}${d.days_with_data<d.days?`<p class="small">Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.</p>`:""}`};
setInterval(()=>{if(view=="netz"&&document.visibilityState=="visible")renderNetz()},5*60e3);
})();
