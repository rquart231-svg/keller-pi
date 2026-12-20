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
// Karte: Bundesländer und Nachbarländer aus netz-geo.js (NETZGEO), Nachbarn als Kreise, Fluss als wandernde Punkte.
const GP=()=>window.NETZPROJ||{lo0:2.6,la1:57.9,k:60,cx:.62479};
const X=lo=>+((lo-GP().lo0)*GP().cx*GP().k).toFixed(1),Y=la=>+((GP().la1-la)*GP().k).toFixed(1);
// Nachbar: [Kreis lon,lat], [Grenzpunkt lon,lat]
const PT={dk:[[9.3,56.05],[9.4,54.85]],se:[[14.2,56.45],[13.3,54.55]],no:[[6.4,57.25],[8.7,54.2]],nl:[[5.5,52.45],[6.9,52.3]],be:[[4.2,51.05],[6.2,50.55]],
  lu:[[5.0,49.55],[6.4,49.75]],fr:[[4.4,48.05],[7.6,48.6]],ch:[[7.7,46.75],[8.4,47.65]],at:[[14.4,47.35],[12.9,47.75]],cz:[[15.3,49.75],[13.2,50.3]],pl:[[17.1,52.2],[14.65,52.4]]};
// Bundesland: Hauptstadt [lon,lat], Name; Beschriftung Land [lon,lat]
const CAP={SH:["Kiel",10.14,54.32,9.55,54.05],HH:["Hamburg",10.0,53.55],MV:["Schwerin",11.41,53.63,12.8,54.0],HB:["Bremen",8.8,53.08],NI:["Hannover",9.73,52.37,8.9,52.85],
  BE:["Berlin",13.40,52.52],BB:["Potsdam",13.06,52.39,13.85,51.85],ST:["Magdeburg",11.63,52.13,11.55,51.65],NW:["Düsseldorf",6.77,51.23,7.55,51.65],HE:["Wiesbaden",8.24,50.08,9.05,50.65],
  TH:["Erfurt",11.03,50.98,10.95,50.55],SN:["Dresden",13.74,51.05,12.85,50.75],RP:["Mainz",8.27,50.0,7.25,49.85],SL:["Saarbrücken",7.0,49.24,6.75,49.5],BW:["Stuttgart",9.18,48.78,9.0,48.3],BY:["München",11.58,48.14,11.6,49.15]};
const CITYSTATE={HH:1,HB:1,BE:1};
const ABBR={NI:"NDS",NW:"NRW",RP:"RLP"};   // gebräuchliche Kürzel, sonst ISO (BY, BW, SH …)
// Lage der Stadtnamen: [1 = rechts / -1 = links vom Punkt, Versatz y]
const LBL={BE:[-1,-9],BB:[1,15],HH:[-1,-7],HB:[-1,-7],SL:[1,15],RP:[-1,-6],HE:[1,10],ST:[-1,-7],BW:[1,15]};
const HOME=[13.59,52.68];
const W=()=>window.NETZGEO?NETZGEO.W:593,H=()=>window.NETZGEO?NETZGEO.H:750;
const DEC=[10.4,51.2];

function nowLine(){const m=typeof MIX!="undefined"&&MIX&&MIX.now,p=typeof PRICE!="undefined"&&PRICE&&PRICE.now,s=N.data&&N.data.now&&N.data.now.sum;
  const gen=m?Object.values(m.mw||{}).reduce((a,b)=>a+b,0):null,it=[];
  if(gen)it.push(["⚡",f(gen/1000,1)+" GW","Erzeugung"]);if(m)it.push(["🌬️",f(m.ren)+" %","Wind + Solar"]);if(m)it.push(["🏭",f(m.co2)+" g","CO₂ je kWh"]);
  if(p&&p.spot!=null)it.push(["💶",f(p.spot,1)+" ct","Börsenpreis"]);if(s!=null)it.push([s>0?"⬅️":"➡️",f(Math.abs(s)/1000,1)+" GW",s>0?"Import":"Export"]);
  return it.length?`<div class="nnow">${it.map(x=>`<div><span>${x[0]}</span><b>${x[1]}</b><small>${x[2]}</small></div>`).join("")}</div>`:""}

function map(d){const now=d.now||{},fl=now.flows||{};const rows=Object.fromEntries(d.countries.map(r=>[r.cc,r]));
  const G=window.NETZGEO,mx=Math.max(500,...Object.values(fl).map(Math.abs));
  let s=`<svg viewBox="0 0 ${W()} ${H()}" class="nmap" role="img" aria-label="Karte Deutschland mit Bundesländern und Stromflüssen zu den Nachbarländern">`;
  if(G){for(const cc in G.countries)s+=`<path d="${G.countries[cc]}" class="ncty"/>`;
    for(const k in G.states)s+=`<path d="${G.states[k].d}" class="nstate"/>`}
  for(const k in CAP){const c=CAP[k],n=G&&G.states[k]?G.states[k].n:k;
    if(c[3]&&!CITYSTATE[k])s+=`<text x="${X(c[3])}" y="${Y(c[4])}" class="nstn"><title>${e(n)}</title>${ABBR[k]||k}</text>`}
  for(const k in CAP){const c=CAP[k],l=LBL[k]||[1,-7];
    s+=`<circle cx="${X(c[1])}" cy="${Y(c[2])}" r="${CITYSTATE[k]?4:3}" class="ncap${CITYSTATE[k]?" ncs":""}"/><text x="${X(c[1])+(l[0]>0?6:-6)}" y="${Y(c[2])+l[1]}" class="ncapn" text-anchor="${l[0]>0?"start":"end"}">${c[0]}</text>`}
  s+=`<text x="${X(HOME[0])+7}" y="${Y(HOME[1])-3}" class="nhome">🏠</text>`;
  for(const cc in PT){const [[lo,la],[blo,bla]]=PT[cc],v=fl[cc],r=rows[cc]||{},own=r.own||{};
    if(v!=null&&Math.abs(v)>=20){
      const ox=X(lo),oy=Y(la),bx=X(blo+(DEC[0]-blo)*.12),by=Y(bla+(DEC[1]-bla)*.12),
        [ax,ay,zx,zy]=v>0?[ox,oy,bx,by]:[bx,by,ox,oy],cx=(ax+zx)/2-(zy-ay)*.15,cy=(ay+zy)/2+(zx-ax)*.15,
        w=2+8*Math.abs(v)/mx,col=v>0?catColor(own.top):"var(--dim)",dur=Math.max(.7,3.2-2.4*Math.abs(v)/mx).toFixed(2),dp=`M${ax},${ay} Q${cx.toFixed(1)},${cy.toFixed(1)} ${zx},${zy}`;
      s+=`<path d="${dp}" class="nline" stroke="${col}" stroke-width="${w.toFixed(1)}"/><path d="${dp}" class="ndots" stroke="${col}" stroke-width="${(w*.75+2.5).toFixed(1)}" style="animation-duration:${dur}s"/>`}
    const nm=r.name||cc.toUpperCase();
    s+=`<g class="nctry" data-cc="${cc}" tabindex="0" role="button" aria-label="${e(nm)} Details"><circle cx="${X(lo)}" cy="${Y(la)}" r="20" fill="${catColor(own.top)}" class="ncirc${N.sel==cc?" nsel":""}"/><text x="${X(lo)}" y="${Y(la)+5}" class="ncc">${cc.toUpperCase()}</text>
      <text x="${X(lo)}" y="${Y(la)-26}" class="ncname">${e(nm)}</text>
      <text x="${X(lo)}" y="${Y(la)+37}" class="nval">${v==null?"–":(v>0?"+":"−")+f(Math.abs(v)/1000,1)+" GW"}</text></g>`}
  s+=`</svg>`;
  const used=[...new Set(d.countries.map(r=>r.own&&r.own.top).filter(Boolean))];
  s+=`<div id="ninfo">${info(d)}</div><div class="nleg">${used.map(c=>`<span><i style="background:${catColor(c)}"></i>${e(c)}</span>`).join("")}<span><i class="nexp"></i>Export</span><span>🏠 Zuhause</span></div>
    <p class="small" style="margin:4px 0 0">Kreisfarbe = größte Stromquelle des Landes. Punkte wandern in Flussrichtung, Dicke und Tempo = Leistung.${now.t?` Grenzflüsse Stand ${hm(now.t)} Uhr (ENTSO-E meldet mit rund einer Stunde Verzug).`:""}</p>`;
  return s}

let N={per:"today",data:null,key:null,t:0,sel:null};
const PERS=[["today","Heute"],["yday","Gestern"],["d7","7 Tage"],["d30","30 Tage"]];

function range(p){const t=new Date(),y=new Date(t-864e5);
  if(p=="yday")return[isoD(y),isoD(y)];if(p=="d7")return[isoD(new Date(t-6*864e5)),isoD(t)];if(p=="d30")return[isoD(new Date(t-29*864e5)),isoD(t)];return[isoD(t),isoD(t)]}

function catColor(name){const c=(N.data&&N.data.cats||[]).find(x=>x.name==name);return c?c.color:"#999"}

function info(d){const r=d.countries.find(x=>x.cc==N.sel);if(!r)return `<p class="small" style="margin:6px 0 0">👆 Land antippen für Details.</p>`;
  const o=r.own||{},v=(d.now&&d.now.flows||{})[r.cc];
  return `<div class="ninfo"><div class="ninfh"><b>${FLAG[r.cc]||""} ${e(r.name)}</b><button class="chip" data-nclose aria-label="Schließen">✕</button></div>
   <div class="row2"><span>Jetzt</span><b>${v==null?"–":v>0?`liefert uns ${f(v/1000,1)} GW`:`bekommt von uns ${f(-v/1000,1)} GW`}</b></div>
   <div class="row2"><span>Im Zeitraum (${PERS.find(p=>p[0]==N.per)[1]})</span><b>${[r.imp?"Import "+gwh(r.imp):"",r.exp?"Export "+gwh(r.exp):""].filter(Boolean).join(" · ")||"kein Austausch"}</b></div>
   <div class="row2"><span>Strommix des Landes${o.kind=="richtwert"?" (Richtwert 2024)":o.kind=="vortag"?" (letzter Tag mit Daten)":""}</span><b>größte Quelle ${e(o.top||"–")}</b></div>
   <div class="row2"><span>☢️ Kernkraft · 🏭 Kohle · 🌬️ Wind+Solar</span><b>${f(o.nuclear)} % · ${f(o.coal)} % · ${f(o.ws)} %</b></div>
   <div class="row2"><span>CO₂ im Mix des Landes</span><b>${f(o.g_kwh)} g/kWh</b></div>
   ${r.imp?`<div class="row2"><span>Unser Import von dort: Kern / Kohle</span><b>${gwh(r.nuclear)} / ${gwh(r.coal)}</b></div>`:""}</div>`}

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
  v.innerHTML=`<div class="ncol"><div class="card"><h2>Deutschland und Nachbarn · jetzt</h2>${nowLine()}${map(d)}</div>
   <div class="card tap nlink" data-nmix><h2>🌍 Strommix und Dunkelflauten <span class="go">›</span></h2><p class="muted" style="margin:0">Deutschland je Stunde, CO₂, alle Dunkelflauten seit 2015 mit Import in dieser Zeit.</p></div></div>
   <div class="ncol"><div class="chips nper">${PERS.map(([k,l])=>`<button class="chip ${k==N.per?"act":""}" data-np="${k}">${l}</button>`).join("")}</div>
   <div class="card"><h2>Import und Export · ${d.start==d.end?new Date(d.start+"T12:00").toLocaleDateString("de-DE",{weekday:"long",day:"numeric",month:"long"}):`${new Date(d.start+"T12:00").toLocaleDateString("de-DE")} bis ${new Date(d.end+"T12:00").toLocaleDateString("de-DE")}`}</h2>
     ${none?`<p class="muted">Für diesen Zeitraum sind noch keine Grenzflüsse gespeichert. Der Pi sammelt sie seit dem Einspielen alle 15 Minuten.</p>`:summary(d)+(d.days_with_data<d.days?`<p class="small">Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.</p>`:"")}</div>
   ${none?"":`<div class="card"><h2>Je Nachbarland</h2>${table(d)}</div>`}
   ${d.start==d.end?hours(d):""}
   <p class="note">Quelle: Energy-Charts (Fraunhofer ISE) mit Daten der ENTSO-E, physikalische Flüsse je Grenze. Vereinfachung: Strom aus einem Land hat dessen Tagesmix; Durchleitung (z. B. französischer Strom über die Schweiz) wird nicht verfolgt. CO₂: direkte Emissionen (UBA-Näherung), wie auf der Strommix-Seite.</p></div>`;
  v.querySelectorAll("[data-np]").forEach(b=>b.onclick=()=>{N.per=b.dataset.np;N.data=null;renderNetz()});
  v.querySelector("[data-nmix]").onclick=()=>openPage("mix");
  const pick=cc=>{N.sel=N.sel==cc?null:cc;v.querySelectorAll(".ncirc").forEach(c=>c.classList.toggle("nsel",c.parentNode.dataset.cc==N.sel));
    q("#ninfo").innerHTML=info(d);const x=q("[data-nclose]");if(x)x.onclick=()=>pick(N.sel)};
  v.querySelectorAll(".nctry").forEach(g=>{g.onclick=()=>pick(g.dataset.cc);g.onkeydown=ev=>{if(ev.key=="Enter"||ev.key==" "){ev.preventDefault();pick(g.dataset.cc)}}});
  const x0=q("[data-nclose]");if(x0)x0.onclick=()=>pick(N.sel);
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
