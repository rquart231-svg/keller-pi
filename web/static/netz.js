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
const LBL={BE:[-1,-9],BB:[1,15],HH:[-1,-7],HB:[-1,-7],SL:[1,15],RP:[-1,-6],HE:[1,10],ST:[1,15],BW:[1,15]};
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
  s+=sumLine(d)+`<div id="ninfo">${info(d)}</div><div class="nleg">${used.map(c=>`<span><i style="background:${catColor(c)}"></i>${e(c)}</span>`).join("")}<span><i class="nexp"></i>Export</span><span>🏠 Zuhause</span></div>
    <p class="small" style="margin:4px 0 0">Kreisfarbe = größte Stromquelle des Landes. Punkte wandern in Flussrichtung, Dicke und Tempo = Leistung.${now.t?` Grenzflüsse Stand ${hm(now.t)} Uhr (ENTSO-E meldet mit rund einer Stunde Verzug).`:""}</p>`;
  return s}

let N={per:"today",data:null,key:null,t:0,sel:null};
const PERS=[["today","Heute"],["yday","Gestern"],["d7","7 Tage"],["d30","30 Tage"]];

function range(p){const t=new Date(),y=new Date(t-864e5);
  if(p=="yday")return[isoD(y),isoD(y)];if(p=="d7")return[isoD(new Date(t-6*864e5)),isoD(t)];if(p=="d30")return[isoD(new Date(t-29*864e5)),isoD(t)];return[isoD(t),isoD(t)]}

function catColor(name){const c=(N.data&&N.data.cats||[]).find(x=>x.name==name);return c?c.color:"#999"}


/* ---------- Zusatzanzeigen nach Vorbild stromnetz-live: alles aus vorhandenen Daten, keine neuen Abrufe beim Pi ---------- */
let X2={t:0,mix:null,price:null,cap:null,capT:0,freq:null};
async function loadExtra(){if(Date.now()-X2.t<60e3)return;X2.t=Date.now();
  const tasks=[api("mix").then(x=>X2.mix=x),api("prices").then(x=>X2.price=x),api("series?keys=grid_frequency&hours=0.5&step=60").then(x=>X2.freq=x)];
  if(Date.now()-X2.capT>3600e3)tasks.push(api("grid/capacity").then(x=>{X2.cap=x;X2.capT=Date.now()}));
  await Promise.allSettled(tasks)}

function todayTiles(){const m=X2.mix,p=X2.price;if(!m||!m.hours||!m.hours.length||m.fallback)return"";
  let gen=0,ws=0,co2=0,val=0,vh=0;const sp={};(p&&p.slots||[]).forEach(x=>{if(x.spot!=null){const h=Math.floor(x.t/3600)*3600;(sp[h]=sp[h]||[]).push(x.spot)}});
  for(const h of m.hours){const g=Object.values(h.mw).reduce((a,b)=>a+b,0);gen+=g;ws+=(h.mw.Wind||0)+(h.mw.Solar||0);co2+=g*h.co2;
    const ps=sp[h.t];if(ps){val+=g*ps.reduce((a,b)=>a+b,0)/ps.length*10;vh+=g}}   // MWh × €/MWh (ct/kWh × 10)
  const T=(i,v,u,l)=>`<div><span>${i}</span><b>${v}<small> ${u}</small></b><em>${l}</em></div>`;
  return `<div class="card"><h2>Deutschland heute · seit Mitternacht bis ${hm(m.hours[m.hours.length-1].t+3600)} Uhr</h2><div class="ntiles">
    ${T("⚡",f(gen/1000,0),"GWh","erzeugt (öffentlich)")}${T("🌬️",f(100*ws/gen,0),"%","Wind + Solar im Schnitt")}
    ${T("🏭",f(co2/1e3/1000,1),"Tsd. t","CO₂ (direkt)")}${vh?T("💶",f(val/1e6,1),"Mio. €","Börsenwert der Erzeugung"):""}</div></div>`}

function sourcesTable(){const m=X2.mix,n=m&&m.now;if(!n)return"";const cap=X2.cap&&X2.cap.mw||{},tot=Object.values(n.mw).reduce((a,b)=>a+b,0)||1;
  const rows=(m.cats||[]).filter(c=>n.mw[c.name]>0).sort((a,b)=>n.mw[b.name]-n.mw[a.name]);
  return `<div class="card"><h2>Woher der Strom gerade kommt · ${hm(n.t)} Uhr</h2><table class="t nsrc"><tr><th>Quelle</th><th>Leistung</th><th>Anteil</th><th>Auslastung</th></tr>
    ${rows.map(c=>{const mw=n.mw[c.name],cp=cap[c.name],u=cp?Math.min(100,100*mw/cp):null;
      return `<tr><td><i style="background:${c.color}"></i>${e(c.name)}</td><td>${f(mw/1000,1)} GW</td><td>${f(100*mw/tot)} %</td>
        <td>${u==null?"–":`<span class="nbarw"><span style="width:${u}%;background:${c.color}"></span></span>${f(u)} %`}</td></tr>`}).join("")}</table>
    <p class="small">Auslastung = jetzige Leistung geteilt durch installierte Leistung${X2.cap&&X2.cap.year?` (Stand ${X2.cap.year}, Energy-Charts)`:""}. Kernkraft ist seit April 2023 abgeschaltet.</p></div>`}

function genChart(){const m=X2.mix;if(!m||!m.hours||m.hours.length<2)return"";
  const cats=(m.cats||[]).filter(c=>m.hours.some(h=>h.mw[c.name]>0)),Wd=innerWidth<600?340:640,Hd=200,pad=24,bw=(Wd-pad)/24;
  const mx=Math.max(...m.hours.map(h=>Object.values(h.mw).reduce((a,b)=>a+b,0)))*1.08;
  const order=[...cats].sort((a,b)=>(b.ren?0:1)-(a.ren?0:1));   // Wind/Solar oben
  let bars="";for(const h of m.hours){const x=pad+hourOf(h.t)*bw;let y=Hd-16;
    for(const c of [...order].reverse()){const v=h.mw[c.name]||0;if(!v)continue;const hh=v/mx*(Hd-26);y-=hh;bars+=`<rect x="${(x+.5).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw-1).toFixed(1)}" height="${hh.toFixed(1)}" fill="${c.color}"/>`}}
  const p=X2.price&&X2.price.slots||[],ps=p.filter(x=>x.spot!=null);let line="";
  if(ps.length){const pmx=Math.max(5,...ps.map(x=>x.spot)),pmn=Math.min(0,...ps.map(x=>x.spot)),py=v=>Hd-16-(v-pmn)/(pmx-pmn)*(Hd-30);
    line=`<polyline fill="none" stroke="var(--text)" stroke-width="1.8" points="${ps.map(x=>`${(pad+(hourOf(x.t)+(x.t%3600)/3600)*bw).toFixed(1)},${py(x.spot).toFixed(1)}`).join(" ")}"/>
      <text x="${Wd}" y="10" class="nax" text-anchor="end">— Börsenpreis ${f(pmn,0)}–${f(pmx,0)} ct</text>`}
  return `<div class="card"><h2>Stromerzeugung heute je Stunde</h2><svg viewBox="0 0 ${Wd} ${Hd}" class="nhours" role="img" aria-label="Erzeugung je Stunde nach Quelle mit Börsenpreis">
    <text x="0" y="10" class="nax">${f(mx/1000,0)} GW</text>${bars}${line}${[0,6,12,18].map(x=>`<text x="${pad+x*bw}" y="${Hd-2}" class="nax">${x} Uhr</text>`).join("")}</svg>
    <div class="nleg">${order.map(c=>`<span><i style="background:${c.color}"></i>${e(c.name)}</span>`).join("")}</div></div>`}

function priceAmpel(){const p=X2.price;if(!p||!p.slots)return"";const ps=p.slots.filter(x=>x.spot!=null);if(ps.length<12)return"";
  const step=ps.length>30?4:1,hrs=[];for(let i=0;i+step<=ps.length;i+=step){const g=ps.slice(i,i+step);hrs.push({t:g[0].t,v:g.reduce((a,b)=>a+b.spot,0)/g.length})}
  let best=null;for(let i=0;i+3<=hrs.length;i++){const v=(hrs[i].v+hrs[i+1].v+hrs[i+2].v)/3;if(!best||v<best.v)best={t:hrs[i].t,v}}
  const top=hrs.reduce((a,b)=>b.v>a.v?b:a),lo=hrs.reduce((a,b)=>b.v<a.v?b:a),now=p.now&&p.now.spot,avg=hrs.reduce((a,b)=>a+b.v,0)/hrs.length;
  const amp=now==null?null:now<=avg*.8||now<=3?["grün","var(--green)","günstig"]:now>=avg*1.2?["rot","var(--red)","teuer"]:["gelb","var(--yellow)","mittel"];
  return `<div class="card"><h2>Strompreis-Ampel · Börse heute</h2>
    ${amp?`<div class="namp"><span class="nampd" style="background:${amp[1]}"></span><b>${f(now,1)} ct/kWh</b><span>jetzt ${amp[2]} (Tagesschnitt ${f(avg,1)} ct)</span></div>`:""}
    <div class="row2"><span>Günstigste 3 Stunden</span><b>${hm(best.t)}–${hm(best.t+3*3600)} Uhr · Ø ${f(best.v,1)} ct</b></div>
    <div class="row2"><span>Teuerste Stunde</span><b>${hm(top.t)} Uhr · ${f(top.v,1)} ct</b></div>
    <div class="row2"><span>Tages-Spread (teuerste − billigste Stunde)</span><b>${f(top.v-lo.v,1)} ct</b></div>
    ${p.stats&&p.stats.negative?`<div class="row2"><span>Viertelstunden mit negativem Preis</span><b>${p.stats.negative}</b></div>`:""}
    <p class="small">Reine Börsenpreise ohne Netzentgelt und Steuern. Dein Festpreis: ${f(p.fixed,2)} ct/kWh.</p></div>`}


/* ---------- Netzbrummen: Summton, dessen Höhe der gemessenen Netzfrequenz folgt (Idee von stromnetz-live) ----------
   Grundton 100 Hz (wie das Brummen eines Trafos: doppelte Netzfrequenz), weich gefiltert, zwei leicht verstimmte Stimmen
   für ein langsames Schweben. Abweichung verstärkt: ±50 mHz = ±2 Halbtöne, damit man die feinen Schwankungen hört.
   Neuer Messwert alle 2 s, der Ton gleitet weich dorthin. Läuft nur, solange der Knopf an ist und die Seite sichtbar ist. */
const HUM={ctx:null,on:false,timer:null,hz:null};
const humPref=()=>localStorage.getItem("kpHum")!=="0";   // Standard: an (Nutzer 20.12.), aus nur wenn selbst ausgeschaltet
const humPitch=hz=>100*Math.pow(2,Math.max(-6,Math.min(6,(hz-50)*1000/50*2))/12);
function humStart(){const C=window.AudioContext||window.webkitAudioContext;if(!C)return false;
  const ctx=HUM.ctx=new C(),t=ctx.currentTime,out=ctx.createGain();out.gain.setValueAtTime(0,t);out.gain.linearRampToValueAtTime(.09,t+2.5);
  const lp=ctx.createBiquadFilter();lp.type="lowpass";lp.frequency.value=520;lp.Q.value=.7;lp.connect(out);out.connect(ctx.destination);
  const lfo=ctx.createOscillator(),lfoG=ctx.createGain();lfo.frequency.value=.12;lfoG.gain.value=.25;   // langsames Atmen der Lautstärke
  const breath=ctx.createGain();breath.gain.value=.75;lfo.connect(lfoG);lfoG.connect(breath.gain);breath.connect(lp);lfo.start();
  HUM.osc=[];for(const [mul,det,vol,type] of [[1,0,.55,"sine"],[1,-4,.45,"sine"],[2,3,.22,"triangle"],[3,0,.08,"sine"]]){
    const o=ctx.createOscillator(),g=ctx.createGain();o.type=type;o.detune.value=det;g.gain.value=vol;o.connect(g);g.connect(breath);
    o.frequency.value=humPitch(HUM.hz||50)*mul;o.start();HUM.osc.push([o,mul])}
  HUM.out=out;HUM.lfo=lfo;return true}
function humSet(hz){HUM.hz=hz;if(!HUM.ctx)return;const t=HUM.ctx.currentTime;for(const [o,mul] of HUM.osc)o.frequency.setTargetAtTime(humPitch(hz)*mul,t,.8)}
function humStop(){if(!HUM.ctx)return;const ctx=HUM.ctx,t=ctx.currentTime;HUM.out.gain.cancelScheduledValues(t);HUM.out.gain.setValueAtTime(HUM.out.gain.value,t);
  HUM.out.gain.linearRampToValueAtTime(0,t+1.2);setTimeout(()=>ctx.close(),1400);HUM.ctx=null}
async function humTick(){if(!HUM.on)return;try{const r=await api("grid/freq");if(r.hz){humSet(r.hz);const el=q("#nhumv");if(el){const dev=(r.hz-50)*1000;el.textContent=`${f(r.hz,3)} Hz · ${dev>=0?"+":"−"}${f(Math.abs(dev))} mHz`}}}catch(err){}}
function humToggle(btn,user){HUM.on=!HUM.on;if(user)localStorage.setItem("kpHum",HUM.on?"1":"0");
  if(HUM.on){if(!humStart()){HUM.on=false;return}humTick();HUM.timer=setInterval(humTick,2000)}else{clearInterval(HUM.timer);humStop()}
  if(btn){btn.classList.toggle("act",HUM.on);btn.textContent=HUM.on?"🔊 Netzbrummen aus":"🔈 Netzbrummen an"}}
document.addEventListener("visibilitychange",()=>{if(document.hidden&&HUM.on)humToggle(q("[data-nhum]"))});

function freqCard(){const s=X2.freq&&X2.freq.series&&X2.freq.series.grid_frequency;if(!s||s.length<3)return"";
  const v=s.map(x=>x[1]).filter(x=>x!=null),cur=v[v.length-1],lo=Math.min(...s.map(x=>x[2]??x[1])),hi=Math.max(...s.map(x=>x[3]??x[1]));
  const Wd=340,Hd=90,rng=.2,y=x=>Hd/2-(x-50)/rng*(Hd/2-6),xx=i=>i*(Wd-2)/(s.length-1)+1;
  const dev=Math.abs(cur-50)*1000,col=dev<50?"var(--green)":dev<100?"var(--yellow)":"var(--red)";
  return `<div class="card"><h2>Netzfrequenz an deinem Hausanschluss</h2>
    <div class="namp"><span class="nampd" style="background:${col}"></span><b>${f(cur,3)} Hz</b><span>${cur>=50?"+":"−"}${f(dev)} mHz zum Soll 50,000 Hz</span></div>
    <div class="nhum"><button class="chip ${HUM.on?"act":""}" data-nhum>${HUM.on?"🔊 Netzbrummen aus":"🔈 Netzbrummen an"}</button><span id="nhumv" class="small">${HUM.on&&HUM.hz?f(HUM.hz,3)+" Hz":"Ton folgt der Frequenz: höher = mehr Strom als Bedarf, tiefer = zu wenig"}</span></div>
    <svg viewBox="0 0 ${Wd} ${Hd}" class="nfreq" preserveAspectRatio="none" role="img" aria-label="Netzfrequenz letzte 30 Minuten">
      <rect x="0" y="${y(50.05)}" width="${Wd}" height="${y(49.95)-y(50.05)}" fill="var(--green)" opacity=".08"/>
      <line x1="0" x2="${Wd}" y1="${y(50)}" y2="${y(50)}" stroke="var(--line)" stroke-dasharray="3 3"/>
      <polygon points="${s.map((x,i)=>`${xx(i).toFixed(1)},${y(x[3]??x[1]).toFixed(1)}`).join(" ")} ${s.map((x,i)=>`${xx(i).toFixed(1)},${y(x[2]??x[1]).toFixed(1)}`).reverse().join(" ")}" fill="var(--load)" opacity=".18"/>
      <polyline points="${s.map((x,i)=>`${xx(i).toFixed(1)},${y(x[1]).toFixed(1)}`).join(" ")}" fill="none" stroke="var(--load)" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>
    <div class="pisx"><span>vor 30 min</span><span>Min ${f(lo,3)} · Max ${f(hi,3)} Hz</span><span>jetzt</span></div>
    <p class="small">Gemessen vom eigenen Wechselrichter, nicht aus dem Internet. Grünes Band ±50 mHz = normaler Betrieb, ab ±200 mHz greift die Regelreserve stark ein.</p></div>`}

function sumLine(d){const fl=(d.now&&d.now.flows)||{},t=N.today&&N.today.total;
  let im=0,ex=0;for(const k in fl){if(fl[k]>0)im+=fl[k];else ex-=fl[k]}
  const sal=(a,b,u,dig)=>{const n=a-b;return `<b style="color:${n>0?"var(--red)":"var(--green)"}">${n>0?"+":"−"}${f(Math.abs(n)/1000,dig)} ${u}</b>`};
  return `<div class="nsum"><div><span>Jetzt</span>Import <b>${f(im/1000,1)} GW</b> · Export <b>${f(ex/1000,1)} GW</b> · Saldo ${sal(im,ex,"GW",1)}</div>
    ${t?`<div><span>Heute bisher</span>Import <b>${f(t.imp/1000,0)} GWh</b> · Export <b>${f(t.exp/1000,0)} GWh</b> · Saldo ${sal(t.imp,t.exp,"GWh",0)}</div>`:""}</div>`}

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
  N.data=await api(`grid/flows?start=${a}&end=${b}`);N.key=key;N.t=Date.now();
  N.today=N.per=="today"?N.data:await api(`grid/flows?start=${isoD(new Date())}&end=${isoD(new Date())}`).catch(()=>null)}

window.renderNetz=async function(force){const v=q("#v-netz");if(!v)return;
  if(!N.data)v.innerHTML=`<div class="card"><span class="muted">Lade Grenzflüsse…</span></div>`;
  try{if(force)N.t=0;await Promise.all([load(),loadExtra()])}catch(err){v.innerHTML=`<div class="card"><p class="muted">Grenzflüsse nicht verfügbar (${e(err.message)}).</p></div>`;return}
  const d=N.data;if(view!="netz")return;
  const none=!d.days_with_data;
  v.innerHTML=`<div class="ncol"><div class="card"><h2>Deutschland und Nachbarn · jetzt</h2>${nowLine()}${map(d)}</div>
   ${freqCard()}
   <div class="card tap nlink" data-nmix><h2>🌍 Strommix und Dunkelflauten <span class="go">›</span></h2><p class="muted" style="margin:0">Deutschland je Stunde, CO₂, alle Dunkelflauten seit 2015 mit Import in dieser Zeit.</p></div></div>
   <div class="ncol"><div class="chips nper">${PERS.map(([k,l])=>`<button class="chip ${k==N.per?"act":""}" data-np="${k}">${l}</button>`).join("")}</div>
   <div class="card"><h2>Import und Export · ${d.start==d.end?new Date(d.start+"T12:00").toLocaleDateString("de-DE",{weekday:"long",day:"numeric",month:"long"}):`${new Date(d.start+"T12:00").toLocaleDateString("de-DE")} bis ${new Date(d.end+"T12:00").toLocaleDateString("de-DE")}`}</h2>
     ${none?`<p class="muted">Für diesen Zeitraum sind noch keine Grenzflüsse gespeichert. Der Pi sammelt sie seit dem Einspielen alle 15 Minuten.</p>`:summary(d)+(d.days_with_data<d.days?`<p class="small">Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.</p>`:"")}</div>
   ${none?"":`<div class="card"><h2>Je Nachbarland</h2>${table(d)}</div>`}
   ${d.start==d.end?hours(d):""}
   ${todayTiles()}${sourcesTable()}${genChart()}${priceAmpel()}
   <p class="note">Quelle: Energy-Charts (Fraunhofer ISE) mit Daten der ENTSO-E, physikalische Flüsse je Grenze. Vereinfachung: Strom aus einem Land hat dessen Tagesmix; Durchleitung (z. B. französischer Strom über die Schweiz) wird nicht verfolgt. CO₂: direkte Emissionen (UBA-Näherung), wie auf der Strommix-Seite.</p></div>`;
  v.querySelectorAll("[data-np]").forEach(b=>b.onclick=()=>{N.per=b.dataset.np;N.data=null;renderNetz()});
  v.querySelector("[data-nmix]").onclick=()=>openPage("mix");
  const pick=cc=>{N.sel=N.sel==cc?null:cc;v.querySelectorAll(".ncirc").forEach(c=>c.classList.toggle("nsel",c.parentNode.dataset.cc==N.sel));
    q("#ninfo").innerHTML=info(d);const x=q("[data-nclose]");if(x)x.onclick=()=>pick(N.sel)};
  v.querySelectorAll(".nctry").forEach(g=>{g.onclick=()=>pick(g.dataset.cc);g.onkeydown=ev=>{if(ev.key=="Enter"||ev.key==" "){ev.preventDefault();pick(g.dataset.cc)}}});
  const hb=v.querySelector("[data-nhum]");if(hb)hb.onclick=()=>humToggle(hb,true);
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
// Browser erlauben Ton erst nach einem Tippen: beim Tippen auf den Reiter "Netz" (oder irgendwo auf der Seite, wenn sie
// direkt mit #netz geöffnet wurde) startet das Brummen automatisch, solange es nicht ausgeschaltet wurde.
document.addEventListener("click",ev=>{if(HUM.on||!humPref()||ev.target.closest("[data-nhum]"))return;
  if(view=="netz"||ev.target.closest('nav button[data-v="netz"]'))humToggle(q("[data-nhum]"))},true);
document.addEventListener("kp:render",ev=>{if(ev.detail.view!="netz"&&HUM.on)humToggle(null)});   // anderer Reiter: Ton aus
})();
