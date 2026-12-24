"use strict";
/* Reiter "Netz" als Leitstand (Vorbild stromnetz-live, Nutzerfotos 20.12.): dunkle Anzeige für TV, PC und Handy.
   Links eine Bühne mit wechselnden Szenen (Karte zoomt in Regionen, Strom-Bilanz), rechts Kennzahlen, Erzeugung,
   Netzfrequenz am Haus und ein Infofeld mit wechselnden Auswertungen. Unten die Auswertung je Zeitraum.
   Daten nur aus vorhandenen Quellen des Pi: /api/grid/* (Grenzflüsse, Frequenz, Verbrauch), /api/mix, /api/prices.
   TV-tauglich: kein color-mix(), keine var() in SVG-Attributen, keine Punkt-Striche der Länge 0. */
(function(){
const q=s=>document.querySelector(s);
const f=(v,d=0)=>v==null||isNaN(v)?"–":(+v).toLocaleString("de-DE",{maximumFractionDigits:d,minimumFractionDigits:d});
const e=s=>String(s==null?"":s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const TZ={timeZone:"Europe/Berlin"};
const hm=t=>new Date(t*1000).toLocaleTimeString("de-DE",Object.assign({hour:"2-digit",minute:"2-digit"},TZ));
const HF=new Intl.DateTimeFormat("en-GB",{hour:"2-digit",hourCycle:"h23",timeZone:"Europe/Berlin"});
const hourOf=t=>parseInt(HF.format(new Date(t*1000)),10)%24;
const gw=mw=>f(mw/1000,1)+" GW";
const gwh=mwh=>!mwh?"–":Math.abs(mwh)>=10000?f(mwh/1000)+" GWh":f(mwh/1000,1)+" GWh";
const num=mwh=>!mwh?"–":f(mwh/1000,Math.abs(mwh)>=10000?0:1);
// Mengen nie als GWh zeigen (Nutzer 21.12.): Menge ÷ abgedeckte Stunden = Leistung im Schnitt in GW
const hrsOf=d=>d&&d.span_h?d.span_h:d&&d.days_with_data?d.days_with_data*24:0;
const gwA=(mwh,d)=>{const h=hrsOf(d);return !mwh||!h?"–":"Ø "+f(mwh/h/1000,mwh/h<9950?1:0)+" GW"};
const gwN=(mwh,d)=>{const h=hrsOf(d);return !h?"–":f(mwh/h/1000,1)};
function loadAvgToday(){const ld=(D.live&&D.live.load_hours)||[],d0=new Date();d0.setHours(0,0,0,0);const a=ld.filter(x=>x[0]>=d0/1000);return a.length?a.reduce((t,x)=>t+x[1],0)/a.length:null}
const tons=t=>t>=1e6?f(t/1e6,2)+" Mio. t":t>=1e4?f(t/1000)+" Tsd. t":f(t)+" t";
const pct=(a,b)=>b?Math.round(100*a/b):0;
const sgn=v=>v>0?"+":v<0?"−":"";
const isoD=d=>d.getFullYear()+"-"+String(d.getMonth()+1).padStart(2,"0")+"-"+String(d.getDate()).padStart(2,"0");
const FLAG={fr:"🇫🇷",pl:"🇵🇱",cz:"🇨🇿",at:"🇦🇹",ch:"🇨🇭",nl:"🇳🇱",be:"🇧🇪",dk:"🇩🇰",se:"🇸🇪",no:"🇳🇴",lu:"🇱🇺"};
const NAME={fr:"Frankreich",pl:"Polen",cz:"Tschechien",at:"Österreich",ch:"Schweiz",nl:"Niederlande",be:"Belgien",dk:"Dänemark",se:"Schweden",no:"Norwegen",lu:"Luxemburg"};
// feste Leitstand-Farben (unabhängig vom hellen/dunklen Design)
const K={text:"#e9eef4",dim:"#8b99a9",line:"#233142",green:"#3ecf8e",yellow:"#f6c344",red:"#ff6159",cyan:"#46c6ef",exp:"#8696a8",gas:"#ff8c42"};
const CATCOL={Wind:"#46c6ef",Solar:"#f6c344",Biomasse:"#7ccf5a",Wasser:"#2f8fd8",Gas:"#ff8c42",Steinkohle:"#9aa6b4",Braunkohle:"#b07a4f",
  Pumpspeicher:"#b59cf0",Kernkraft:"#e46fb0",Sonstige:"#d6dde5"};
const cc=n=>CATCOL[n]||"#999";

/* ---------- Karte ---------- */
const GP=()=>window.NETZPROJ||{lo0:2.6,la1:57.9,k:60,cx:.62479};
const X=lo=>+((lo-GP().lo0)*GP().cx*GP().k).toFixed(1),Y=la=>+((GP().la1-la)*GP().k).toFixed(1);
const W=()=>window.NETZGEO?NETZGEO.W:593,H=()=>window.NETZGEO?NETZGEO.H:750;
// Nachbar: [Kreis lon,lat], [Grenzpunkt lon,lat]
const PT={dk:[[9.3,56.05],[9.4,54.85]],se:[[14.2,56.45],[13.3,54.55]],no:[[6.4,57.25],[8.7,54.2]],nl:[[5.3,52.75],[6.9,52.3]],be:[[4.2,51.05],[6.2,50.55]],
  lu:[[5.0,49.55],[6.4,49.75]],fr:[[4.4,48.05],[7.6,48.6]],ch:[[7.7,46.75],[8.4,47.65]],at:[[14.4,47.35],[12.9,47.75]],cz:[[15.3,49.75],[13.2,50.3]],pl:[[17.1,52.2],[14.65,52.4]]};
// Bundesland: Hauptstadt, lon, lat, [Kürzel lon, lat]
const CAP={SH:["Kiel",10.14,54.32,9.55,54.05],HH:["Hamburg",10.0,53.55],MV:["Schwerin",11.41,53.63,12.8,54.0],HB:["Bremen",8.8,53.08],NI:["Hannover",9.73,52.37,9.3,52.72],
  BE:["Berlin",13.40,52.52],BB:["Potsdam",13.06,52.39,13.9,51.7],ST:["Magdeburg",11.63,52.13,11.9,51.75],NW:["Düsseldorf",6.77,51.23,7.55,51.65],HE:["Wiesbaden",8.24,50.08,9.05,50.65],
  TH:["Erfurt",11.03,50.98,10.95,50.55],SN:["Dresden",13.74,51.05,12.85,50.75],RP:["Mainz",8.27,50.0,7.25,49.85],SL:["Saarbrücken",7.0,49.24,6.75,49.5],BW:["Stuttgart",9.18,48.78,9.0,48.3],BY:["München",11.58,48.14,11.6,49.15]};
const SIDE={nl:-1,be:-1,lu:-1,fr:-1,pl:1,cz:1,at:1};
const CITY={HH:1,HB:1,BE:1},ABBR={NI:"NDS",NW:"NRW",RP:"RLP"};
const LBL={BE:[-1,-9],BB:[1,24],HH:[-1,-7],HB:[-1,-7],SL:[1,15],RP:[-1,-6],HE:[1,10],ST:[-1,13],BW:[1,15]};
const HOME=[13.59,52.68],DEC=[10.4,51.2];
// Bühne: Szenen. z = Ausschnitt [lon, lat, Höhe in Breitengraden], nb = Nachbarn der Region, hl = hervorgehobene Länder
const STAGE=[
  {t:"Dein Haus · Energie jetzt",house:1},
  {t:"Dein Tag · Sonne, Verbrauch, Akku",day:1},
  {t:"Zuhause · Haus, Carport und Himmel jetzt",home3d:1},
  {t:"Deutschland · Stromflüsse zuletzt gemeldet",z:null},
  {t:"Norden · Skandinavien",z:[10.4,55.0,4.6],nb:["dk","se","no","nl"],hl:["SH","MV","HH","HB","NI"]},
  {t:"Westen · Benelux, Frankreich",z:[6.3,50.2,5.8],nb:["nl","be","lu","fr","ch"],hl:["NW","RP","SL"]},
  {t:"Süden und Osten",z:[13.0,49.4,6.9],nb:["ch","at","cz","pl"],hl:["BY","BW","SN"]},
  {t:"Brandenburg · Zuhause",z:[14.25,52.4,3.2],hl:["BB","BE"],home:1},
  {t:"Was wäre wenn … (Werte von jetzt)",wwi:1},
  {t:"Weht der Wind woanders? · Wind je Netzgebiet",z:[10.4,51.2,8],rg:1},
  {t:"Gedankenexperiment · jetzt ohne Kohle und Gas",z:null,nofos:1},
  {t:"Woher kommt der Strom, wohin geht er?",sankey:1},
  {t:"Faktencheck · Strommix seit 2015",facts:1}];
const INFO=[["haus","Heute bei dir"],["dich","Was kostet Strom dich gerade?"],["warum","Warum der Preis?"],["imp","Import · heute"],["akku","Dein Akku"],["price","Börsenpreis"],["spread","Preis-Spanne heute"],["neg","Negativpreise"],
  ["rek","Deine Rekorde"],["t24","Die letzten 24 Stunden"],["jump","Sprung zur vollen Stunde"],["fq","Netzqualität heute"],["gas","Gasspeicher"],["lng","LNG-Terminals"],["stor","Batteriespeicher"],["pump","Pumpspeicher"],
  ["teil","Strompreis-Anteile"],["eingr","Netzeingriffe"],["kost","Energiewende-Kosten"],["ausbau","Ausbau gegen Ziel 2030"],["einsp","Eingespeist statt installiert"],["eu","CO₂ im Ländervergleich"],["prog","Prognose gegen Wirklichkeit"],["wx","Wetter und Sonne"],["unw","Wetterwarnungen · Tag und Nacht"],["gen","Erzeugung DE"],["src","Auslastung · jetzt"],["last","Netzbelastung"],["low","Dunkelflaute"],["fakt","Feste Annahmen · Stand"]];
const STAGE_MS=16000,INFO_MS=13000;

let D={xT:0,fc:null,lng:null,jump:null,ev:null,pump:null,stor:null,gas:null,eingr:null,gT:0,facts:null,fT:0,hs:null,plan:null,rec:null,wx:null,hT:0,flows:null,mix:null,price:null,priceTom:null,cap:null,capT:0,live:null,lows:null,lowsT:0,t:0};
let S={stage:0,info:0,paused:false,pausedI:false,pausedT:false,stT:0,inT:0,timers:[],vb:null,sel:null};
let N={per:"today",data:null,key:null};

function svgAsp(){const svg=q("#v-netz .ltmap");return svg&&svg.clientWidth&&svg.clientHeight?svg.clientWidth/svg.clientHeight:W()/H()}
function fit(x0,y0,x1,y1){const a=svgAsp();let w=x1-x0,h=y1-y0,cx=(x0+x1)/2,cy=(y0+y1)/2;if(w/h<a)w=h*a;else h=w/a;return[cx-w/2,cy-h/2,w,h]}
function vbFor(sc){if(sc&&sc.rg){const x0=X(5.5),y0=Y(55.3),y1=Y(47.0);let x1=X(15.4);if(innerWidth>=600)x1=x0+(x1-x0)/.43;return fit(x0,y0,x1,y1)}
  if(!sc||!sc.z){const pad=30;return fit(-pad,-pad,W()+pad,H()+pad)}const [lo,la,h]=sc.z,vh=h*GP().k,vw=vh*.8;
  let x0=X(lo)-vw/2,x1=X(lo)+vw/2,y0=Y(la)-vh/2,y1=Y(la)+vh/2;
  (sc.nb||[]).forEach(k=>{const [[a,b]]=PT[k],px=X(a),py=Y(b);x0=Math.min(x0,px-(SIDE[k]<0?140:55));x1=Math.max(x1,px+(SIDE[k]>0?140:55));y0=Math.min(y0,py-45);y1=Math.max(y1,py+50)});
  return fit(x0,y0,x1,y1)}
function topCat(r){return r&&r.own&&r.own.top}

/* ---------- Tag und Nacht, Wetterwarnungen ---------- */
// Sonnenstand (Näherung nach NOAA/Astronomical Almanac, Genauigkeit ~0,1°): Deklination, Rektaszension, Sternzeit
function sunAt(ms){const R=Math.PI/180,d=(ms-946728e6)/864e5,g=(357.529+.98560028*d)*R,qq=280.459+.98564736*d,
  L=(qq+1.915*Math.sin(g)+.02*Math.sin(2*g))*R,ep=(23.439-3.6e-7*d)*R,ra=Math.atan2(Math.cos(ep)*Math.sin(L),Math.cos(L))/R,
  dec=Math.asin(Math.sin(ep)*Math.sin(L))/R,gm=(18.697374558+24.06570982441908*d)%24;return{dec,c:ra-gm*15}}
function sunElev(lon,lat,ms){const R=Math.PI/180,s=sunAt(ms),H=(lon-s.c)*R;
  return Math.asin(Math.sin(lat*R)*Math.sin(s.dec*R)+Math.cos(lat*R)*Math.cos(s.dec*R)*Math.cos(H))/R}
// Halbe Taglänge (Stundenwinkel in Grad) für Breite lat und Sonnenhöhe h0
function halfDay(lat,h0,dec){const R=Math.PI/180,x=(Math.sin(h0*R)-Math.sin(lat*R)*Math.sin(dec*R))/(Math.cos(lat*R)*Math.cos(dec*R));return x>=1?0:x<=-1?180:Math.acos(x)/R}
// Nachtschatten: je Stufe (Sonnenuntergang, bürgerliche, nautische Dämmerung) ein Polygon östlich bzw. westlich der Grenze
const NOP=[.34,.2,.16];
function nightSvg(ms){ms=ms||Date.now();const s=sunAt(ms),L0=-8,L1=30,B0=40,B1=64;let c=s.c;while(c<-170)c+=360;while(c>=190)c-=360;
  const cl=v=>Math.max(L0,Math.min(L1,v)),lats=[];for(let la=B1;la>=B0-1e-9;la-=.5)lats.push(la);
  let out="",line="";[-.833,-6,-12].forEach((h0,i)=>{// Nacht = [c+H0, c+360−H0] (östlich) bzw. [c−360+H0, c−H0] (westlich), je auf den Kartenausschnitt begrenzt
    const ev=[],ev2=[],mo=[],mo2=[];lats.forEach(la=>{const H0=halfDay(la,h0,s.dec);ev.push([cl(c+H0),la]);ev2.push([cl(c+360-H0),la]);mo.push([cl(c-H0),la]);mo2.push([cl(c-360+H0),la])});
    const P=pts=>pts.map(p=>`${X(p[0])},${Y(p[1])}`).join(" ");
    out+=`<polygon points="${P(ev)} ${P(ev2.reverse())}" fill="#000" fill-opacity="${NOP[i]}"/><polygon points="${P(mo2)} ${P(mo.reverse())}" fill="#000" fill-opacity="${NOP[i]}"/>`;
    ev.length=0;lats.forEach(la=>ev.push([cl(c+halfDay(la,h0,s.dec)),la]));mo.length=0;lats.forEach(la=>mo.push([cl(c-halfDay(la,h0,s.dec)),la]));
    if(!i){const seg=pts=>pts.filter(p=>p[0]>L0&&p[0]<L1);[ev,mo].forEach(a=>{const b=seg(a);if(b.length>1)line+=`<polyline points="${P(b)}" class="lterm"/>`})}});
  return out+line}
const WCOL={2:"#f6c344",3:"#ff8c42",4:"#ff6159",5:"#c26bff"},WNAME={2:"Wetterwarnung",3:"markantes Wetter",4:"Unwetter",5:"extremes Unwetter"};
function warnSvg(){const W=D.warn,G=window.NETZGEO;if(!W||!W.states||!G)return"";let s="";
  for(const k in W.states){const lv=W.states[k];if(lv>=2&&G.states[k])s+=`<path d="${G.states[k].d}" fill="${WCOL[lv]}" fill-opacity="${lv>=4?.42:.28}" stroke="${WCOL[lv]}" stroke-width="1.4" stroke-opacity=".9" class="lwarn"/>`}
  return s}
function mapLayers(){const n=q("#ltnight"),w=q("#ltwarn");if(n)n.innerHTML=nightSvg();if(w)w.innerHTML=warnSvg();const l=q("#v-netz .ltmwl"),c=D.warn&&D.warn.states?Object.keys(D.warn.states).length:0;if(l)l.textContent=c?` · Land farbig = Warnung`:""}
function sunTimes(lon,lat,ms){const d0=new Date(ms);d0.setHours(12,0,0,0);const s=sunAt(+d0),H0=halfDay(lat,-.833,s.dec);
  // Sonnenhöchststand: Stundenwinkel 0 → Zeitpunkt, an dem c = lon
  let dc=lon-s.c;while(dc>180)dc-=360;while(dc<-180)dc+=360;const noon=+d0-dc/15*36e5;
  return{up:H0>0&&H0<180?(noon-H0/15*36e5)/1e3:null,down:H0>0&&H0<180?(noon+H0/15*36e5)/1e3:null,noon:noon/1e3}}
function mapSvg(){const d=D.flows,G=window.NETZGEO;if(!d)return"";const fl=(d.now&&d.now.flows)||{},rows={};d.countries.forEach(r=>rows[r.cc]=r);
  const mx=Math.max(500,...Object.values(fl).map(Math.abs));
  let s=`<svg class="ltmap" viewBox="0 0 ${W()} ${H()}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Karte Deutschland mit Stromflüssen zu den Nachbarländern"><rect x="-2000" y="-2000" width="6000" height="6000" fill="#0b1219"/>`;
  if(G){for(const k in G.countries)s+=`<path d="${G.countries[k]}" class="lcty"/>`;
    for(const k in G.states)s+=`<path d="${G.states[k].d}" class="lst" data-st="${k}"/>`;
    s+=`<g id="ltwarn">${warnSvg()}</g>`}
  s+=`<g id="ltnight">${nightSvg()}</g>`;
  for(const k in CAP){const c=CAP[k];if(c[3]&&!CITY[k])s+=`<g transform="translate(${X(c[3])} ${Y(c[4])})"><g class="lmk"><text class="lstn">${ABBR[k]||k}</text></g></g>`}
  for(const k in CAP){const c=CAP[k],l=LBL[k]||[1,-7];
    s+=`<g transform="translate(${X(c[1])} ${Y(c[2])})"><g class="lmk"><circle r="${CITY[k]?4.2:3.2}" class="lcap${CITY[k]?" lcs":""}"/><text x="${l[0]>0?6:-6}" y="${l[1]}" class="lcapn${k=="BE"?" lcb":""}" text-anchor="${l[0]>0?"start":"end"}">${c[0]}</text></g></g>`}
  s+=`<g transform="translate(${X(HOME[0])} ${Y(HOME[1])})"><g class="lmk"><circle r="9" class="lhomec"/><text y="4.5" class="lhome">🏠</text></g></g>`;
  for(const k in PT){const [[lo,la],[blo,bla]]=PT[k],v=fl[k];if(v==null||Math.abs(v)<20)continue;
    const col=v>0?cc(topCat(rows[k])):K.exp,ox=X(lo),oy=Y(la),bx=X(blo+(DEC[0]-blo)*.12),by=Y(bla+(DEC[1]-bla)*.12),
      a=v>0?[ox,oy,bx,by]:[bx,by,ox,oy],qx=(a[0]+a[2])/2-(a[3]-a[1])*.15,qy=(a[1]+a[3])/2+(a[2]-a[0])*.15,
      w=2+8*Math.abs(v)/mx,dur=Math.max(.7,3.2-2.4*Math.abs(v)/mx).toFixed(2),dp=`M${a[0]},${a[1]} Q${qx.toFixed(1)},${qy.toFixed(1)} ${a[2]},${a[3]}`;
    s+=`<path d="${dp}" class="lline" style="stroke:${col};stroke-width:${w.toFixed(1)}px"/><path d="${dp}" class="ldots" style="stroke:${col};stroke-width:${(w*.7+2.5).toFixed(1)}px;animation-duration:${dur}s"/>`}
  const wide=(q("#ltstb")&&q("#ltstb").clientWidth||900)>=480;
  for(const k in PT){const [[lo,la]]=PT[k],v=fl[k],r=rows[k],vt=v==null?"–":sgn(v)+f(Math.abs(v)/1000,1)+" GW";
    s+=`<g transform="translate(${X(lo)} ${Y(la)})" class="lnb" data-cc="${k}"><g class="lmk"><circle r="20" class="lnbc${S.sel==k?" lsel":""}" style="fill:${cc(topCat(r))}"/><text y="5" class="lncc">${k.toUpperCase()}</text>
      ${wide&&SIDE[k]?`<text x="${SIDE[k]*27}" y="-3" class="lnn" style="text-anchor:${SIDE[k]<0?"end":"start"}">${NAME[k]}</text><text x="${SIDE[k]*27}" y="17" class="lnv" style="text-anchor:${SIDE[k]<0?"end":"start"}">${vt}</text>`
        :`<text y="-27" class="lnn">${NAME[k]}</text><text y="38" class="lnv">${vt}</text>`}</g></g>`}
  return s+`</svg>`}

function setVB(vb){const svg=q("#v-netz .ltmap");if(!svg)return;svg.setAttribute("viewBox",vb.map(x=>x.toFixed(1)).join(" "));
  const w=svg.clientWidth||W(),lt=q("#v-netz .lt"),fs=lt?parseFloat(getComputedStyle(lt).fontSize):15,k=w<480?.8:fs/14;
  svg.style.setProperty("--iz",(vb[2]/w*k).toFixed(4));svg.classList.toggle("lzm",vb[3]<H()*.7);svg.classList.toggle("lsm",w<700);S.vb=vb}
function zoomTo(vb,ms){const from=S.vb||[0,0,W(),H()],t0=performance.now();
  if(!ms||matchMedia("(prefers-reduced-motion: reduce)").matches){setVB(vb);return}
  const step=now=>{const p=Math.min(1,(now-t0)/ms),k=p<.5?2*p*p:1-Math.pow(-2*p+2,2)/2;setVB(from.map((a,i)=>a+(vb[i]-a)*k));if(p<1)requestAnimationFrame(step)};
  requestAnimationFrame(step)}

/* ---------- Strom-Bilanz (Sankey) ---------- */
function sankey(){const m=D.mix,n=m&&m.now,fl=D.flows&&D.flows.now&&D.flows.now.flows;if(!n)return`<p class="ltmuted">Noch keine Erzeugungsdaten.</p>`;
  const order=["Wind","Solar","Biomasse","Wasser","Gas","Braunkohle","Steinkohle","Pumpspeicher","Sonstige","Kernkraft"];
  const L=order.filter(k=>n.mw[k]>50).map(k=>({l:k,v:n.mw[k],c:cc(k)})),R=[];
  const imp=[],exp=[];for(const k in (fl||{})){if(fl[k]>30)imp.push([k,fl[k]]);else if(fl[k]<-30)exp.push([k,-fl[k]])}
  imp.sort((a,b)=>b[1]-a[1]);exp.sort((a,b)=>b[1]-a[1]);
  const box=q("#ltstb"),nar=!!box&&box.clientWidth>0&&box.clientWidth<560;
  const grp=(arr,word,col,dash)=>{const out=arr.slice(0,3).map(([k,v])=>({l:`${word} ${nar?k.toUpperCase():NAME[k]}`,v,c:col,dash}));const rest=arr.slice(3).reduce((a,b)=>a+b[1],0);
    if(rest>30)out.push({l:nar?`${word} +${arr.length-3}`:`${word} ${arr.length-3} weitere`,v:rest,c:col,dash});return out};
  L.push(...grp(imp,"Import","#a78bfa"));
  const gen=L.reduce((a,b)=>a+b.v,0),load=D.live&&D.live.load;
  R.push({l:nar?"Verbrauch":"Verbrauch Deutschland",v:load||Math.max(0,gen-exp.reduce((a,b)=>a+b[1],0)),c:"#5b6b7d",big:1});R.push(...grp(exp,nar?"→":"Export",K.green));
  const sl=L.reduce((a,b)=>a+b.v,0),sr=R.reduce((a,b)=>a+b.v,0);
  if(sr-sl>200)L.push({l:nar?"Sonstige":"Eigenerzeugung u. a.",v:sr-sl,c:"#3a4757",hatch:1});else if(sl-sr>200)R.push({l:nar?"Rest":"Speicher, Netzverluste u. a.",v:sl-sr,c:"#3a4757"});
  const bw=box&&box.clientWidth||760,bh=box&&box.clientHeight||560,Wv=Math.max(320,bw),Hv=Math.max(260,bh-90),fr=nar?[.31,.45,.475,.6]:[.31,.49,.515,.7],
    T=Math.max(sl,sr),gap=4,[x1,x2,x3,x4]=fr.map(x=>Math.round(x*Wv)),kL=(Hv-gap*(L.length-1))/T,kR=(Hv-gap*(R.length-1))/T,kM=Hv/T;
  let s=`<svg viewBox="0 0 ${Wv} ${Hv+40}" class="ltsk${nar?" ltskn":""}" role="img" aria-label="Strom-Bilanz Deutschland jetzt"><text x="${(x2+x3)/2}" y="12" class="lskh" text-anchor="middle">Stromnetz DE</text><text x="${(x2+x3)/2}" y="31" class="lskv" text-anchor="middle">${gw(T)}</text>`;
  let yl=36,ym=36;const mid=[];
  L.forEach(it=>{const h=it.v*kL,hm2=it.v*kM;const p=`M${x1},${yl} C${(x1+x2)/2},${yl} ${(x1+x2)/2},${ym} ${x2},${ym} L${x2},${ym+hm2} C${(x1+x2)/2},${ym+hm2} ${(x1+x2)/2},${yl+h} ${x1},${yl+h} Z`;
    s+=`<path d="${p}" style="fill:${it.c}" class="lskr"/><rect x="${x1-8}" y="${yl}" width="8" height="${Math.max(1,h)}" style="fill:${it.c}"/>`;
    if(h>=9)s+=`<text x="${x1-14}" y="${yl+h/2+5}" class="lskl" text-anchor="end">${e(it.l)} <tspan class="lskn">${nar?f(it.v/1000,1):gw(it.v)}</tspan></text>`;
    yl+=h+gap;ym+=hm2});
  s+=`<rect x="${x2}" y="36" width="${x3-x2}" height="${Hv}" class="lskm"/>`;
  let yr=36;ym=36;
  R.forEach(it=>{const h=it.v*kR,hm2=it.v*kM;const p=`M${x3},${ym} C${(x3+x4)/2},${ym} ${(x3+x4)/2},${yr} ${x4},${yr} L${x4},${yr+h} C${(x3+x4)/2},${yr+h} ${(x3+x4)/2},${ym+hm2} ${x3},${ym+hm2} Z`;
    s+=`<path d="${p}" style="fill:${it.c}" class="lskr${it.big?" lskbig":""}"/><rect x="${x4}" y="${yr}" width="8" height="${Math.max(1,h)}" style="fill:${it.c}"/>`;
    if(it.big)s+=`<text x="${x4+16}" y="${yr+Math.min(h/2,60)-4}" class="lskl"><tspan class="lskn">${gw(it.v)}</tspan><tspan x="${x4+16}" dy="18">${e(it.l)}</tspan></text>`;
    else if(h>=9)s+=`<text x="${x4+16}" y="${yr+h/2+5}" class="lskl"><tspan class="lskn">${gw(it.v)}</tspan> ${e(it.l)}</text>`;
    yr+=h+gap;ym+=hm2});
  return s+`</svg><p class="ltfoot">${nar?"Werte in GW. ":""}Erzeugung ${hm(n.t)}–${hm(n.t+3600)} Uhr, Grenzflüsse ${D.flows.now&&D.flows.now.t?hm(D.flows.now.t):"–"} Uhr. Wer wen beliefert, ist nicht messbar: alles läuft über das Netz.</p>`}

/* ---------- Dein Haus (Daten vom Wechselrichter, Plan, Wetter) ---------- */
const HC={pv:"#f6c344",load:"#5aa7ff",bat:"#3ecf8e",grid:"#b59cf0",exp:"#46c6ef"};
// Unter 1 kW in Watt (Nutzer 22.12.: 40 W sahen als „0,0 kW“ nach Fehler aus)
const kw=w=>{const a=Math.abs(w||0);return a<995?f(Math.round(a/10)*10)+" W":f(a/1000,1)+" kW"};
const kwh=v=>v==null?"–":f(v,v>=100?0:1)+" kWh";
// Energie aus Leistungskurve [[t s, kW], …] (Trapez, Lücken über 30 min zählen nicht)
const areaKwh=a=>{let e=0;for(let i=1;i<a.length;i++){const dt=a[i][0]-a[i-1][0];if(dt>0&&dt<=1800)e+=(a[i][1]+a[i-1][1])/2*dt/3600}return e};
// Der Tageszähler des Wechselrichters zählt in 0,1-kWh-Schritten: morgens steht dort noch 0,0, obwohl die Kurve schon Sonne zeigt.
// Unter 1 kWh deshalb die Fläche unter der eigenen Leistungskurve (D.hs.series.pv, W) nehmen, wenn sie größer ist (Nutzer 22.12.).
const pvKwhTxt=cnt=>{const h=D.hs&&D.hs.series,c=h&&h.pv?h.pv.map(p=>[p[0],p[1]/1000]):null,v=pvToday(cnt,c);return v!=null&&v<1?f(v,2)+" kWh":kwh(v)};
const pvToday=(cnt,curve)=>{const ar=curve&&curve.length>1?areaKwh(curve):null;if(cnt==null)return ar;return cnt<1&&ar!=null?Math.max(cnt,ar):cnt};
function sumNow(){return typeof SUM!="undefined"&&SUM&&SUM.flow?SUM:null}
function houseFlows(fw){const P=Math.max(0,fw.pv||0),L=Math.max(0,fw.load||0),B=fw.battery||0,G=fw.grid||0;
  const s2h=Math.min(P,L),s2b=B<0?Math.min(-B,Math.max(0,P-s2h)):0,s2g=G<0?-G:0,b2h=B>0?B:0,g2b=B<0?Math.max(0,-B-s2b):0,g2h=G>0?Math.max(0,G-g2b):0;
  return {s2h,s2b,s2g,b2h,g2h,g2b,P,L,B,G}}
function houseFlow(){const S0=sumNow();if(!S0)return`<p class="ltmuted">Keine Hausdaten.</p>`;const fw=S0.flow,x=houseFlows(fw);
  const box=q("#ltstb"),w=Math.max(320,box&&box.clientWidth||700),h=Math.max(300,(box&&box.clientHeight||560)-70),r=Math.max(34,Math.min(w,h)*.1);
  const yP=r+14,yH=h-r-58,yM=(yP+yH)/2-6,N={pv:[w*.5,yP],bat:[Math.max(r+30,w*.17),yM],grid:[Math.min(w-r-30,w*.83),yM],home:[w*.5,yH]};
  const mx=Math.max(2500,x.P,x.L,Math.abs(x.B),Math.abs(x.G));
  const line=(a,b,v,col)=>{const [x1,y1]=N[a],[x2,y2]=N[b],dx=x2-x1,dy=y2-y1,l=Math.hypot(dx,dy),ux=dx/l,uy=dy/l,p=`M${(x1+ux*r).toFixed(1)},${(y1+uy*r).toFixed(1)} L${(x2-ux*r).toFixed(1)},${(y2-uy*r).toFixed(1)}`;
    if(v<30)return`<path d="${p}" style="stroke:#223040;stroke-width:2px;fill:none"/>`;const wd=(2+9*v/mx).toFixed(1),dur=Math.max(.6,2.6-2*v/mx).toFixed(2);
    return`<path d="${p}" class="lline" style="stroke:${col};stroke-width:${wd}px;opacity:.3"/><path d="${p}" class="ldots" style="stroke:${col};stroke-width:${(+wd*.7+3).toFixed(1)}px;animation-duration:${dur}s"/>`};
  let s=`<svg viewBox="0 0 ${w} ${h}" class="lthf" role="img" aria-label="Energiefluss in deinem Haus jetzt">`;
  s+=line("pv","home",x.s2h,HC.pv)+line("pv","bat",x.s2b,HC.pv)+line("pv","grid",x.s2g,HC.exp)+line("bat","home",x.b2h,HC.bat)+line("grid","home",x.g2h,HC.grid)+line("grid","bat",x.g2b,HC.grid);
  const node=(k,ic,lab,val,sub,col)=>{const [cx,cy]=N[k];return`<g transform="translate(${cx.toFixed(1)} ${cy.toFixed(1)})"><circle r="${r}" style="fill:#0d141c;stroke:${col};stroke-width:3"/>
    <text y="${(r*.28).toFixed(1)}" class="lhfi" style="font-size:${(r*.8).toFixed(0)}px">${ic}</text>
    ${k=="pv"?`<text x="${(r+14).toFixed(1)}" y="-4" class="lhfl" style="text-anchor:start">${lab}</text><text x="${(r+14).toFixed(1)}" y="22" class="lhfv" style="fill:${col};text-anchor:start">${val}</text>`
      :`<text y="${(r+22).toFixed(1)}" class="lhfl">${lab}</text><text y="${(r+46).toFixed(1)}" class="lhfv" style="fill:${col}">${val}</text>${sub?`<text y="${(r+66).toFixed(1)}" class="lhfs">${sub}</text>`:""}`}</g>`};
  const eta=S0.battery_eta,es=eta&&eta.hours!=null?(eta.mode=="leer"?`reicht noch ${f(eta.hours,1)} h`:`voll in ${f(eta.hours,1)} h`):"";
  s+=node("pv","☀️","Sonne",kw(x.P),"","#f6c344")+node("grid","🔌","Netz",kw(x.G),Math.abs(x.G)<30?"ruhig":x.G>0?"Bezug":"Einspeisung",HC.grid)
    +node("bat","🔋",`Akku ${f(fw.soc)} %`,kw(x.B),Math.abs(x.B)<30?"ruht":(x.B<0?"lädt":"entlädt")+(es?" · "+es:""),HC.bat)+node("home","🏠","Haus",kw(x.L),"",HC.load);
  s+=`</svg>`;
  const L=x.L||1,ps=pct(x.s2h,L),pb=pct(x.b2h,L),pg=Math.max(0,100-ps-pb);
  return s+`<div class="lthbar"><i style="width:${ps}%;background:${HC.pv}"></i><i style="width:${pb}%;background:${HC.bat}"></i><i style="width:${pg}%;background:${HC.grid}"></i></div>
    <p class="ltexp">Gerade kommt dein Strom zu <b style="color:${HC.pv}">${ps} %</b> von der Sonne, <b style="color:${HC.bat}">${pb} %</b> aus dem Akku und <b style="color:${HC.grid}">${pg} %</b> aus dem Netz.</p>`}

function dayChart(){const hs=D.hs&&D.hs.series,pl=D.plan;if(!hs||!hs.pv)return`<p class="ltmuted">Noch keine Tageswerte.</p>`;
  const box=q("#ltstb"),w=Math.max(320,box&&box.clientWidth||700),h=Math.max(260,(box&&box.clientHeight||560)-120),L=46,R=46,T=14,Bm=26;
  const d0=new Date();d0.setHours(0,0,0,0);const t0=d0.getTime()/1000,t1=t0+86400,now=Date.now()/1000;
  const fut=(pl&&pl.series||[]).filter(p=>p.t>=now-900&&p.t<t1);
  const pv=hs.pv.map(p=>[p[0],p[1]/1000]),ld=(hs.load_power||[]).map(p=>[p[0],p[1]/1000]),soc=(hs.battery_soc||[]).map(p=>[p[0],p[1]]);
  const fpv=fut.map(p=>[p.t,p.pv*4]),fld=fut.map(p=>[p.t,p.load*4]),fsoc=fut.map(p=>[p.t,p.soc]);
  const mx=Math.max(1,...pv.map(p=>p[1]),...ld.map(p=>p[1]),...fpv.map(p=>p[1]),...fld.map(p=>p[1]))*1.1;
  const xx=t=>L+(t-t0)/86400*(w-L-R),yk=v=>T+(1-v/mx)*(h-T-Bm),ys=v=>T+(1-v/100)*(h-T-Bm);
  const pts=(a,y)=>a.map(p=>`${xx(p[0]).toFixed(1)},${y(p[1]).toFixed(1)}`).join(" ");
  let s=`<svg viewBox="0 0 ${w} ${h}" class="lthd" role="img" aria-label="Dein Tag: Sonne, Verbrauch und Akku">`;
  for(let k=0;k<=4;k++){const v=mx/1.1*k/4,y=yk(v);s+=`<line x1="${L}" x2="${w-R}" y1="${y.toFixed(1)}" y2="${y.toFixed(1)}" style="stroke:#1a2532"/><text x="${L-6}" y="${(y+4).toFixed(1)}" class="lax" text-anchor="end">${f(v,1)}</text>`}
  [0,25,50,75,100].forEach(v=>s+=`<text x="${w-R+6}" y="${(ys(v)+4).toFixed(1)}" class="lax" style="fill:${HC.bat}">${v} %</text>`);
  for(let hr=0;hr<=24;hr+=(w<500?6:3))s+=`<text x="${xx(t0+hr*3600).toFixed(1)}" y="${h-6}" class="lax" text-anchor="middle">${hr==24?"":hr+" Uhr"}</text>`;
  if(pv.length>1)s+=`<polygon points="${xx(pv[0][0]).toFixed(1)},${yk(0)} ${pts(pv,yk)} ${xx(pv[pv.length-1][0]).toFixed(1)},${yk(0)}" style="fill:${HC.pv};opacity:.28"/><polyline points="${pts(pv,yk)}" style="fill:none;stroke:${HC.pv};stroke-width:2.5"/>`;
  if(fpv.length>1)s+=`<polyline points="${pts(fpv,yk)}" style="fill:none;stroke:${HC.pv};stroke-width:2;stroke-dasharray:6 5;opacity:.8"/>`;
  if(ld.length>1)s+=`<polyline points="${pts(ld,yk)}" style="fill:none;stroke:${HC.load};stroke-width:2"/>`;
  if(fld.length>1)s+=`<polyline points="${pts(fld,yk)}" style="fill:none;stroke:${HC.load};stroke-width:1.6;stroke-dasharray:6 5;opacity:.7"/>`;
  if(soc.length>1)s+=`<polyline points="${pts(soc,ys)}" style="fill:none;stroke:${HC.bat};stroke-width:2.5"/>`;
  if(fsoc.length>1)s+=`<polyline points="${pts(fsoc,ys)}" style="fill:none;stroke:${HC.bat};stroke-width:2;stroke-dasharray:6 5;opacity:.8"/>`;
  const xn=xx(now);s+=`<line x1="${xn.toFixed(1)}" x2="${xn.toFixed(1)}" y1="${T}" y2="${h-Bm}" style="stroke:#fff;stroke-dasharray:3 4;opacity:.7"/><text x="${(xn+5).toFixed(1)}" y="${T+12}" class="lax lax2">jetzt</text>`;
  s+=`<text x="${L}" y="${T-2}" class="lax">kW</text></svg>`;
  const t=sumNow()&&SUM.today||{},rest=pl&&pl.pv?pl.pv.today_rest_kwh:null;
  return s+`<div class="ltleg"><span><i style="background:${HC.pv}"></i>Sonne</span><span><i style="background:${HC.load}"></i>Verbrauch</span><span><i style="background:${HC.bat}"></i>Akku-Stand</span><span><i class="ltdash"></i>Plan bis Mitternacht</span></div>
    <p class="ltexp">Heute bisher <b style="color:${HC.pv}">${pvKwhTxt(t.pv_energy_today)}</b> Sonne und <b style="color:${HC.load}">${kwh(t.load_energy_today)}</b> Verbrauch.${rest!=null?` Bis Mitternacht erwartet: noch ${kwh(rest)} von der Sonne.`:""}</p>`}

function houseInfo(k){const S0=sumNow();
  if(k=="haus"){if(!S0)return`<p class="ltmuted">Keine Hausdaten.</p>`;const t=S0.today||{},m=S0.money_today||{},a=S0.autarky_today;
    const row=(ic,l,v,em)=>`<div class="ltr"><span>${ic} ${l}</span><b>${v}</b><em>${em||""}</em></div>`;
    return `<div class="ltbigrow"><div><small>Selbst versorgt</small><b style="color:${HC.bat}">${f(a)} %</b></div><div><small>Gespart heute</small><b style="color:${HC.pv}">${f(m.saved_eur,2)} €</b></div></div>
      ${row("☀️","Sonne erzeugt",pvKwhTxt(t.pv_energy_today))}${row("🏠","Verbraucht",kwh(t.load_energy_today))}${row("🔌","Aus dem Netz",kwh(t.import_today),m.grid_eur!=null?f(m.grid_eur,2)+" €":"")}
      ${row("↗️","Eingespeist",kwh(t.export_today),m.feed_eur?f(m.feed_eur,2)+" €":"")}
      <p class="ltfoot">Selbst versorgt = Anteil deines Verbrauchs, der heute nicht aus dem Netz kam. Gespart = selbst genutzter Strom × dein Tarif.</p>`}
  if(k=="akku"){if(!S0)return`<p class="ltmuted">Keine Hausdaten.</p>`;const fw=S0.flow,eta=S0.battery_eta,pl=D.plan,res=pl&&pl.reserve&&pl.reserve.setting_pct,b0=pl&&pl.blocks&&pl.blocks[0];
    const soc=fw.soc||0,col=soc>=60?HC.bat:soc>=30?K.yellow:K.red;
    return `<div class="ltakku"><div class="ltakb"><i style="height:${soc}%;background:${col}"></i>${res?`<em style="bottom:${res}%"></em>`:""}</div>
      <div><b style="color:${col}">${f(soc)} %</b><span>${S0.battery_kwh!=null?f(S0.battery_kwh,1)+" kWh im Akku":""}</span>
      <span>${Math.abs(fw.battery||0)<30?"Akku ruht":(fw.battery<0?"lädt mit ":"liefert ")+kw(fw.battery)}${eta&&eta.hours!=null?` · ${eta.mode=="leer"?"reicht noch":"voll in"} ${f(eta.hours,1)} h`:""}</span>
      ${res?`<span>Notstrom-Reserve: <b>${f(res)} %</b> (Strich)</span>`:""}</div></div>
      ${b0?`<div class="ltplan"><small>Plan ${e(b0.when||"")}</small><b>${e(b0.title)}</b><p>${e(b0.why||"")}</p></div>`:""}`}
  if(k=="rek"){const R=D.rec,t=S0&&S0.today;if(!R||!t)return`<p class="ltmuted">Rekorde werden geladen.</p>`;
    const now={pv:t.pv_energy_today||0,self:Math.max(0,(t.load_energy_today||0)-(t.import_today||0)),load:t.load_energy_today||0};
    const lab={pv:"☀️ Sonne erzeugt",self:"🏠 Sonne selbst genutzt",load:"⚡ Verbrauch"};
    const mn=new Date().toLocaleDateString("de-DE",{month:"long"});
    return Object.keys(lab).map(k2=>{const bm=R.month&&R.month.best&&R.month.best[k2],by=R.year&&R.year.best&&R.year.best[k2],ref=bm?bm.kwh:0,p=ref?Math.min(100,100*now[k2]/ref):0;
      return `<div class="ltrec"><div class="ltrech"><span>${lab[k2]}</span><b>${kwh(now[k2])}</b></div><div class="ltut"><i style="width:${p}%;background:${k2=="load"?HC.load:HC.pv}"></i></div>
        <small>Bester Tag im ${mn}: ${bm?kwh(bm.kwh):"–"}${by?` · im Jahr: ${kwh(by.kwh)}`:""}</small></div>`}).join("")+`<p class="ltfoot">Balken = heute im Vergleich zum besten Tag des Monats.</p>`}
  if(k=="wx"){const W0=D.wx,pl=D.plan;if(!W0||!W0.now)return`<p class="ltmuted">Wetter wird geladen.</p>`;const n=W0.now,tm=W0.tomorrow||{},td=W0.today||{};
    return `<div class="ltwx"><b>${f(n.temp,1)} °C</b><span>${e(n.text||"")}${n.wind!=null?` · Wind ${f(n.wind)} km/h`:""}</span></div>
      <div class="ltr"><span>Heute</span><b>${f(td.min)}–${f(td.max)} °C</b><em>☀️ ${f(td.sun_h,1)} h</em></div>
      <div class="ltr"><span>Morgen · ${e(tm.text||"")}</span><b>${f(tm.min)}–${f(tm.max)} °C</b><em>☀️ ${f(tm.sun_h,1)} h</em></div>
      ${pl&&pl.pv?`<div class="ltr"><span>☀️ Solar-Prognose morgen</span><b style="color:${HC.pv}">${kwh(pl.pv.tomorrow_kwh)}</b><em></em></div>`:""}
      <p class="ltfoot">Prognose aus DWD-Wetter für deine Dachflächen, vorsichtig gerechnet.</p>`}
  return""}

/* ---------- Faktencheck (ehrlich: Stärken und Schwächen nebeneinander) ---------- */
function factsChart(){const F=D.facts,Y=F&&F.years;if(!Y||Y.length<2)return`<p class="ltmuted">Archiv seit 2015 wird geladen.</p>`;
  const box=q("#ltstb"),w=Math.max(320,box&&box.clientWidth||700),h=Math.max(260,(box&&box.clientHeight||560)-150),L=50,R=40,T=18,Bm=26;
  const mxp=Math.max(40,...Y.map(y=>Math.max(y.wind??y.ws,y.solar??0,y.coal,y.nuclear)))*1.08,mxg=Math.max(...Y.map(y=>y.g_kwh))*1.15,bw=(w-L-R)/Y.length;
  const yp=v=>T+(1-v/mxp)*(h-T-Bm),yg=v=>T+(1-v/mxg)*(h-T-Bm),narrow=bw<34,yNow=new Date().getFullYear();
  let s=`<svg viewBox="0 0 ${w} ${h}" class="lthd" role="img" aria-label="Strommix Deutschland je Jahr seit 2015">`;
  [0,20,40,60].filter(v=>v<mxp).forEach(v=>s+=`<line x1="${L}" x2="${w-R}" y1="${yp(v).toFixed(1)}" y2="${yp(v).toFixed(1)}" style="stroke:#1a2532"/><text x="${L-6}" y="${(yp(v)+4).toFixed(1)}" class="lax" text-anchor="end">${v} %</text>`);
  // Wind und Solar als eigene Balken (Nutzer 23.12.): zusammen verwischt es, dass vor allem Solar zugebaut wurde
  Y.forEach((y,i)=>{const x0=L+i*bw,b=(bw-6)/4;
    [[y.wind??y.ws,K.cyan],[y.solar??0,K.yellow],[y.coal,"#b07a4f"],[y.nuclear,"#e46fb0"]].forEach(([v,c],j)=>s+=`<rect x="${(x0+3+j*b).toFixed(1)}" y="${yp(v).toFixed(1)}" width="${Math.max(1,b-1).toFixed(1)}" height="${(yp(0)-yp(v)).toFixed(1)}" style="fill:${c}" rx="2"/>`);
    if(!narrow||(i%2==0&&i<Y.length-2)||i==Y.length-1)s+=`<text x="${(x0+bw/2).toFixed(1)}" y="${h-6}" class="lax" text-anchor="middle">${narrow?"'"+String(y.year).slice(2):y.year}${y.year==yNow?"*":""}</text>`});
  s+=`<polyline points="${Y.map((y,i)=>`${(L+i*bw+bw/2).toFixed(1)},${yg(y.g_kwh).toFixed(1)}`).join(" ")}" style="fill:none;stroke:#fff;stroke-width:2.2;stroke-dasharray:6 4"/>`;
  Y.forEach((y,i)=>{if(i==0||i==Y.length-1)s+=`<circle cx="${(L+i*bw+bw/2).toFixed(1)}" cy="${yg(y.g_kwh).toFixed(1)}" r="4" style="fill:#fff"/><text x="${(L+i*bw+bw/2+(i==0?8:-8)).toFixed(1)}" y="${(yg(y.g_kwh)-9).toFixed(1)}" class="lax lax2" text-anchor="${i==0?"start":"end"}">${y.g_kwh} g</text>`});
  s+=`</svg>`;const a=Y[0],z=Y.filter(y=>y.year<yNow).pop()||Y[Y.length-1];   // Text immer mit dem letzten vollen Jahr
  return s+`<div class="ltleg"><span><i style="background:${K.cyan}"></i>Wind</span><span><i style="background:${K.yellow}"></i>Solar</span><span><i style="background:#b07a4f"></i>Kohle</span><span><i style="background:#e46fb0"></i>Kernkraft</span><span><i class="ltdash"></i>CO₂ je kWh</span>${Y[Y.length-1].year==yNow?`<span>* Jahr läuft noch</span>`:""}</div>
    <div class="ltpc"><div class="ltpro"><b>Läuft gut</b>${a.wind!=null?`Wind ${a.year} ${f(a.wind)} % → ${z.year} ${f(z.wind)} %, Solar ${f(a.solar)} % → ${f(z.solar)} %.`:`Wind + Solar ${a.year} ${f(a.ws)} % → ${z.year} ${f(z.ws)} %.`} Kohle ${f(a.coal)} % → ${f(z.coal)} %. CO₂ je kWh ${a.g_kwh} → ${z.g_kwh} g.</div>
    <div class="ltcon"><b>Kehrseite</b>Kernkraft ${f(a.nuclear)} % → ${f(z.nuclear)} %: der Atomausstieg kam vor dem Kohleausstieg. Wind und Sonne schwanken: Dunkelflauten und Import bleiben.</div></div>`}

function priceWhy(){const p=priceNow(),n=D.mix&&D.mix.now,ld=D.live&&D.live.load;if(p==null||!n||!ld)return`<p class="ltmuted">Daten fehlen gerade.</p>`;
  const ws=wsNow(),gas=n.mw.Gas||0,coal=(n.mw.Braunkohle||0)+(n.mw.Steinkohle||0),imp=saldoNow()||0,res=ld-ws;
  let col,head,why;
  if(p<0){col=K.green;head="Überschuss: Strom ist zu viel da";why=`Wind und Sonne liefern ${gw(ws)} bei ${gw(ld)} Verbrauch. Kraftwerke, die nicht abschalten können, und feste Vergütungen drücken den Preis unter null. Ein Zeichen für fehlende Speicher.`}
  else if(res<ld*.3){col=K.green;head=res<ld*.1?"Wind und Sonne decken fast alles":"Wind und Sonne decken das meiste";why=`Nach Wind und Solar bleiben nur ${gw(Math.max(0,res))} Restbedarf. Teure Kraftwerke werden kaum gebraucht, das drückt den Preis.`}
  // 6 ct/kWh: eigene Annahme, darunter liegen allein Brennstoff und CO₂ eines Gaskraftwerks meist höher
  else if(gas>=6000&&p<6){col=K.yellow;head="Gas läuft mit, setzt den Preis aber kaum";why=`Gaskraftwerke liefern ${gw(gas)}, der Preis ist dafür aber zu niedrig. Viele laufen vermutlich für Fernwärme oder Industrie.`}
  else if(gas>=6000){col=K.red;head="Wahrscheinlich setzen Gaskraftwerke den Preis";why=`Nach Wind und Solar fehlen ${gw(res)}. Die letzten davon liefern Gaskraftwerke (${gw(gas)}). An der Börse bestimmt das teuerste noch gebrauchte Kraftwerk den Preis für alle (Merit-Order).`}
  else if(coal>=8000){col=K.yellow;head="Kohle deckt den Restbedarf";why=`Nach Wind und Solar fehlen ${gw(res)}. Kohlekraftwerke liefern ${gw(coal)}, Gas nur ${gw(gas)}. Kohle ist günstiger als Gas, der CO₂-Preis macht sie aber teurer.`}
  else{col=K.yellow;head="Mischlage";why=`Nach Wind und Solar fehlen ${gw(res)}, gedeckt aus Kohle (${gw(coal)}), Gas (${gw(gas)}) und Biomasse/Wasser.`}
  if(imp<-3000)why+=` Gleichzeitig gehen ${gw(-imp)} ins Ausland.`;
  if(imp>3000)why+=` Dazu kommen ${gw(imp)} Import.`;
  const mx=Math.max(ld,ws+1),bar=(l,v,c)=>`<div class="ltu"><span>${l}</span><div class="ltut"><i style="width:${Math.min(100,100*Math.max(0,v)/mx)}%;background:${c}"></i></div><b>${f(Math.max(0,v)/1000,1)} GW</b></div>`;
  return `<div class="ltwhy" style="border-color:${col}"><small>Börsenpreis jetzt ${f(p,1)} ct/kWh</small><b style="color:${col}">${head}</b></div>
    ${bar("Verbrauch",ld,"#5b6b7d")}${bar("Wind + Solar",ws,K.green)}${bar("Restbedarf",res,K.yellow)}${bar("Gaskraftwerke",gas,K.gas)}${bar("Kohlekraftwerke",coal,"#b07a4f")}
    <p class="ltexp">${why}</p><p class="ltfoot">Restbedarf = Verbrauch minus Wind und Solar. Liefern Kraftwerke mehr, geht der Überschuss ins Ausland. Vereinfacht: Die Börse rechnet europaweit.</p>`}

function negInfo(){const F=D.facts,N=F&&F.neg;if(!N)return`<p class="ltmuted">Börsendaten werden geladen.</p>`;const ys=Object.keys(N).map(Number).sort();if(!ys.length)return`<p class="ltmuted">Keine Preisdaten.</p>`;
  const cur=ys[ys.length-1],prev=ys.length>1?ys[0]:null,a=N[cur],b=prev?N[prev]:null,[w,h]=chartWH(140),bw=(w-10)/12,mx=Math.max(10,...a.neg,...(b?b.neg:[0]));
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Stunden mit negativem Strompreis je Monat">`;
  for(let m=0;m<12;m++){const x=5+m*bw,hh=v=>(h-24)*v/mx;
    if(b)s+=`<rect x="${(x+2).toFixed(1)}" y="${(h-20-hh(b.neg[m])).toFixed(1)}" width="${(bw/2-2).toFixed(1)}" height="${hh(b.neg[m]).toFixed(1)}" style="fill:#3a4b5e"/>`;
    s+=`<rect x="${(x+bw/2).toFixed(1)}" y="${(h-20-hh(a.neg[m])).toFixed(1)}" width="${(bw/2-2).toFixed(1)}" height="${hh(a.neg[m]).toFixed(1)}" style="fill:${K.cyan}"/>`;
    if(m%(w<380?3:2)==0)s+=`<text x="${(x+bw/2).toFixed(1)}" y="${h-4}" class="lax" text-anchor="middle">${new Date(2026,m,1).toLocaleDateString("de-DE",{month:"short"})}</text>`}
  s+=`<text x="${w-2}" y="13" class="lax" text-anchor="end">${mx} h</text></svg>`;const sum=x=>x.reduce((p,c)=>p+c,0);
  return s+`<div class="ltleg"><span><i style="background:${K.cyan}"></i>${cur}</span>${b?`<span><i style="background:#3a4b5e"></i>${prev}</span>`:""}</div>
    <div class="ltr"><span>Stunden unter 0 ct</span><b>${f(sum(a.neg))} h</b><em>${b?`${cur} bisher · ganzes Jahr ${prev}: ${f(sum(b.neg))} h`:""}</em></div>
    <div class="ltr"><span>Stunden über 20 ct</span><b>${f(sum(a.high))} h</b><em>${b?`${cur} bisher · ganzes Jahr ${prev}: ${f(sum(b.high))} h`:""}</em></div>
    <p class="ltfoot">Negativ = mehr Strom als Bedarf, meist mittags im Sommer. Zeigt fehlende Speicher, ist aber gut für dynamische Tarife.</p>`}

/* Feste Jahreszahlen (keine Schnittstelle): EEG-Konto (Übertragungsnetzbetreiber) und Netzengpass-Kosten (Bundesregierung, BT-Drs. 21/7804).
   Einmal im Jahr von Hand nachtragen. */
const KOST={eeg:[[2024,18.5],[2025,16.5],[2027,17.5,1]],eng:[[2024,2.95,1.07],[2025,3.08,1.37]],ew:83.5,
  src:"Übertragungsnetzbetreiber (EEG-Konto, Prognose Okt. 2026), Bundesregierung BT-Drs. 21/7804. Jahreswerte"};
function kostInfo(){const E=KOST.eeg,N=KOST.eng,mx=Math.max(...E.map(x=>x[1])),last=E.filter(x=>!x[2]).pop(),nl=N[N.length-1];
  const row=(l,v,c,sub)=>`<div class="ltu"><span>${l}</span><div class="ltut"><i style="width:${100*v/mx}%;background:${c}"></i></div><b>${f(v,1)} Mrd. €</b>${sub?`<em>${sub}</em>`:""}</div>`;
  return `<div class="ltwhy" style="border-color:${K.yellow}"><small>Pro Einwohner und Jahr</small><b style="color:${K.yellow}">≈ ${f(last[1]*1000/KOST.ew)} € Förderung + ${f(nl[1]*1000/KOST.ew)} € Netzengpässe</b></div>
    <div class="ltsub">Ökostrom-Förderung (EEG)</div>
    ${E.map(x=>row(x[0]+(x[2]?" Prognose":""),x[1],x[2]?"#5b6b7d":K.green)).join("")}
    <div class="ltsub">Netzengpässe (in den Netzentgelten)</div>
    ${N.map(x=>row(String(x[0]),x[1],"#46c6ef")).join("")}<p class="ltmuted" style="margin:2px 0 0">Davon Reserve-Kraftwerke: ${N.map(x=>`${x[0]} ${f(x[2],1)} Mrd. €`).join(", ")}</p>
    <p class="ltexp">Seit 2022 zahlt der Bund die Förderung, nicht mehr die Stromkunden. Engpässe entstehen vor allem, weil Leitungen von Nord nach Süd fehlen. Nicht enthalten: Netzausbau. 2026 ist noch nicht abgerechnet.</p>
    <p class="ltfoot">Quelle: ${e(KOST.src)}.</p>`}
function partsInfo(){const P=D.facts&&D.facts.price_parts;if(!P)return`<p class="ltmuted">Wird geladen.</p>`;
  const cols=["#46c6ef","#b59cf0","#ff8c42","#f6c344","#7ccf5a","#e46fb0"];
  return `<div class="ltbig" style="margin:0 0 6px">${f(P.total,1)}<small> ct/kWh Ø Haushalt</small></div>
    <div class="ltbar" style="height:20px">${P.parts.map((x,i)=>`<i style="width:${100*x[1]/P.total}%;background:${cols[i]}"></i>`).join("")}</div>
    ${P.parts.map((x,i)=>`<div class="ltr"><span><i class="ltsq" style="background:${cols[i]}"></i>${e(x[0])}</span><b>${f(x[1],2)} ct</b><em>${pct(x[1],P.total)} %</em></div>`).join("")}
    <p class="ltfoot">Quelle: ${e(P.source)}. Rund 4 von 10 Cent sind Beschaffung und Vertrieb, der Rest Netz und Staat. Gilt für neue Verträge im Oktober 2026.</p>`}

function gasInfo(){const G=D.gas,L=G&&G.latest;if(!L)return staleNote(G)||`<p class="ltmuted">Gasspeicher-Daten werden geladen.</p>`;const P=G.last_year;
  const col=L.full>=60?K.green:L.full>=35?K.yellow:K.red,[w,h]=chartWH(130),S0=G.series||[];
  const cut=new Date(L.day);cut.setMonth(cut.getMonth()-12);const ly=S0.filter(p=>new Date(p[0])<=new Date(P?P.day:0)).slice(-120),cur=S0.slice(-120);
  const xx=(i,n)=>4+i*(w-8)/Math.max(1,n-1),yy=v=>h-18-(v/100)*(h-36);
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Füllstand Gasspeicher">`;
  [0,50,100].forEach(v=>s+=`<line x1="0" x2="${w}" y1="${yy(v).toFixed(1)}" y2="${yy(v).toFixed(1)}" style="stroke:#1a2532"/><text x="${w-2}" y="${(yy(v)-3).toFixed(1)}" class="lax" text-anchor="end">${v} %</text>`);
  if(ly.length>1)s+=`<polyline points="${ly.map((p,i)=>`${xx(i,ly.length).toFixed(1)},${yy(p[1]).toFixed(1)}`).join(" ")}" style="fill:none;stroke:#5b6b7d;stroke-width:2;stroke-dasharray:5 4"/>`;
  if(cur.length>1)s+=`<polyline points="${cur.map((p,i)=>`${xx(i,cur.length).toFixed(1)},${yy(p[1]).toFixed(1)}`).join(" ")}" style="fill:none;stroke:${col};stroke-width:2.5"/>`;
  s+=`<text x="4" y="${h-3}" class="lax">vor 4 Monaten</text><text x="${w-4}" y="${h-3}" class="lax" text-anchor="end">${new Date(L.day).toLocaleDateString("de-DE")}</text></svg>`;
  const d=P?L.full-P.full:null;
  return `<div class="ltwx"><b style="color:${col}">${f(L.full,1)} %</b><span>${f(L.twh)} TWh im Speicher · ${L.trend<0?"wird entnommen":"wird befüllt"} (${sgn(L.trend)}${f(Math.abs(L.trend),2)} %/Tag)</span></div>${s}
    <div class="ltleg"><span><i style="background:${col}"></i>${new Date(L.day).getFullYear()}</span>${P?`<span><i class="ltdash" style="border-color:#5b6b7d"></i>Vorjahr</span>`:""}</div>
    ${P?`<div class="ltr"><span>Gleicher Tag im Vorjahr</span><b>${f(P.full,1)} %</b><em>${sgn(d)}${f(Math.abs(d),1)} Pkt.</em></div>`:""}
    ${staleNote(G)}<p class="ltfoot">Gasspeicher sind der Winterpuffer für Heizungen und Gaskraftwerke. Quelle: ${e(G.source)}.</p>`}

function eingrInfo(){const E0=D.eingr,M=E0&&E0.months;if(!M||!M.length)return`<p class="ltmuted">Netzeingriffe werden geladen${E0&&E0.error?" (Fehler beim Abruf)":""}.</p>`;
  const [w,h]=chartWH(140),bw=(w-8)/M.length,tot=x=>x.rd_down_ee+x.rd_down_conv+x.rd_down_other,mx=Math.max(1,...M.map(tot));
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Netzeingriffe je Monat">`;
  M.forEach((x,i)=>{let y=h-18;const x0=4+i*bw;[[x.rd_down_ee,K.green],[x.rd_down_conv,"#9aa6b4"],[x.rd_down_other,"#5b6b7d"]].forEach(([v,c])=>{const hh=(h-30)*v/mx;y-=hh;
      s+=`<rect x="${(x0+1).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${hh.toFixed(1)}" style="fill:${c}${x.partial?";opacity:.55":""}"/>`});
    if(i%(w<380?4:2)==0||i==M.length-1)s+=`<text x="${(x0+bw/2).toFixed(1)}" y="${h-4}" class="lax" text-anchor="middle">${new Date(x.month+"-15").toLocaleDateString("de-DE",{month:"short"})}</text>`});
  s+=`<text x="${w-2}" y="12" class="lax" text-anchor="end">max. ${f(mx)} GWh im Monat</text></svg>`;
  const full=M.filter(x=>!x.partial),sum=k=>full.reduce((a,x)=>a+x[k],0),hrs=full.reduce((a,x)=>{const [y,m]=x.month.split("-").map(Number);return a+24*new Date(y,m,0).getDate()},0),avg=v=>hrs?`Ø ${f(v/hrs,1)} GW`:"–";const ee=sum("rd_down_ee");
  return s+`<div class="ltleg"><span><i style="background:${K.green}"></i>Ökostrom gedrosselt</span><span><i style="background:#9aa6b4"></i>Kohle/Gas gedrosselt</span><span><i style="background:#5b6b7d"></i>Sonstige</span></div>
    <div class="ltr"><span>Ökostrom gedrosselt</span><b>${avg(ee)}</b><em>${ee/3.5>=1000?f(ee/3500,1)+" Mio.":f(ee/3.5)+" Tsd."} Haushalte ein Jahr lang</em></div>
    <div class="ltr"><span>Ersatz-Kraftwerke hochgefahren</span><b>${avg(sum("rd_up"))}</b><em></em></div>
    ${staleNote(E0)}${E0.error&&!E0.stale?`<p class="ltstale">⚠️ Netzbetreiber-Daten gerade nicht vollständig abrufbar. Neuer Versuch läuft automatisch.</p>`:""}<p class="ltfoot">Redispatch: Droht eine Leitung zu überlasten, drosseln die Netzbetreiber Anlagen vor dem Engpass und fahren Ersatz-Kraftwerke dahinter hoch. Blasse Säule = laufender Monat. Bezahlt wird das über die Netzentgelte. Summen: letzte ${full.length} volle Monate. Quelle: netztransparenz.de.</p>`}

function storInfo(){const S0=D.stor,Y=S0&&S0.years;if(!Y||!Y.length)return staleNote(S0)||`<p class="ltmuted">Speicherdaten werden geladen.</p>`;
  const z=Y[Y.length-1],ld=(D.live&&D.live.load)||55000,pw=Math.min(z.gw,ld/1000);
  const [w,h]=chartWH(120),bw=(w-8)/Y.length,mx=Math.max(...Y.map(y=>y.gwh))*1.1;
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Batteriespeicher in Deutschland je Jahr">`;
  Y.forEach((y,i)=>{const hh=(h-30)*y.gwh/mx,x0=4+i*bw;s+=`<rect x="${(x0+2).toFixed(1)}" y="${(h-18-hh).toFixed(1)}" width="${(bw-4).toFixed(1)}" height="${hh.toFixed(1)}" rx="2" style="fill:${K.green}"/>`;
    if(i%(w<380?3:2)==0||i==Y.length-1)s+=`<text x="${(x0+bw/2).toFixed(1)}" y="${h-4}" class="lax" text-anchor="middle">${y.year}</text>`});
  s+=`<text x="${w-2}" y="12" class="lax" text-anchor="end">${f(mx/1.1)} GWh</text></svg>`;
  return `<div class="ltwx"><b style="color:${K.green}">${f(z.gwh,1)} GWh</b><span>Batteriespeicher ${z.year} · ${f(z.gw,1)} GW Leistung</span></div>${s}
    <div class="ltr"><span>Alle zusammen könnten liefern</span><b>${pw>0?`${f(100*pw/(ld/1000))} % für ${f(z.gwh/pw,1)} h`:"–"}</b><em>des Verbrauchs jetzt (${f(ld/1000)} GW)</em></div>
    ${staleNote(S0)}<p class="ltfoot">Batterien wachsen schnell und glätten Tagesspitzen. Für Wochen ohne Wind und Sonne reichen sie bei weitem nicht. Pumpspeicher sind nicht mitgezählt. Quelle: ${e(S0.source)}.</p>`}

/* ---------- Ausbau 21.12.: Stundensprung, Prognose, 24 h, Pumpspeicher, LNG, für dich, Netzbelastung ---------- */
const sg=v=>(v>0?"+":v<0?"−":"")+f(Math.abs(v));
function jumpInfo(){const J=D.jump,H=J&&J.hours;if(!H||!H.length)return staleNote(J)||`<p class="ltmuted">Frequenzmessung der letzten Stunden fehlt noch.</p>`;
  const z=H[H.length-1],B=J.biggest,[w,h]=chartWH(120),bw=(w-8)/24,mx=Math.max(60,...H.map(x=>Math.abs(x.dev50_mhz))),y0=(h-18)/2,sc=(y0-8)/mx;
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Frequenzausschlag zu jeder vollen Stunde"><line x1="0" x2="${w}" y1="${y0}" y2="${y0}" style="stroke:${K.line}"/>`;
  H.forEach((x,i)=>{const v=x.dev50_mhz,hh=Math.abs(v)*sc,x0=4+(24-H.length+i)*bw;
    s+=`<rect x="${(x0+1).toFixed(1)}" y="${(v>0?y0-hh:y0).toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${Math.max(1,hh).toFixed(1)}" rx="1" style="fill:${Math.abs(v)>=40?K.yellow:v>0?K.cyan:"#b59cf0"}"/>`;
    const hr=+hm(x.hour).slice(0,2),cx=x0+bw/2;if(hr%6==0&&cx>20&&cx<w-30)s+=`<text x="${cx.toFixed(1)}" y="${h-4}" class="lax" text-anchor="middle">${hr} Uhr</text>`});
  s+=`<text x="${w-2}" y="10" class="lax" text-anchor="end">+${f(mx)} mHz</text><text x="${w-2}" y="${h-21}" class="lax" text-anchor="end">−${f(mx)} mHz</text></svg>`;
  return `<div class="ltwhy" style="border-color:${K.yellow}"><small>Stundenwechsel ${hm(z.hour)} Uhr, gemessen an deinem Hausanschluss</small><b style="color:${Math.abs(z.jump_mhz)>=40?K.yellow:Math.abs(z.jump_mhz)>=10?K.cyan:K.green}">${Math.abs(z.jump_mhz)<10?"kaum Ausschlag":`Sprung ${sg(z.jump_mhz)} mHz`}${z.recovery_s!=null&&Math.abs(z.jump_mhz)>=10?`, nach ${f(z.recovery_s)} s wieder ruhig`:""}</b></div>${s}
    <div class="ltr"><span>Größte Abweichung von 50 Hz in 24 h</span><b>${sg(B.dev50_mhz)} mHz</b><em>${hm(B.hour)} Uhr</em></div>
    <div class="ltr"><span>Dafür nötige Regelleistung (Europa)</span><b>≈ ${f(B.fcr_mw)} MW</b><em>Richtwert</em></div>
    <p class="ltexp">Zur vollen Stunde ändern Kraftwerke und Stromhändler gleichzeitig ihren Fahrplan. Die Erzeugung springt schneller als der Verbrauch, die Frequenz zuckt. Schnelle Reserve in ganz Europa fängt das in Sekunden ab.</p>
    <p class="ltfoot">Balken = Abweichung von 50 Hz je volle Stunde, gelb ab 40 mHz. ${e(J.fcr_note)}.</p>`}

function progInfo(){const P=D.fc,T=P&&P.today;if(!T||!T.solar)return staleNote(P)||`<p class="ltmuted">Prognosen werden geladen.</p>`;
  const off={};T.wind_offshore.hours.forEach(x=>off[x[0]]=x);const d0=T.wind_onshore.hours.length?T.wind_onshore.hours[0][0]:0;
  const hrs=T.wind_onshore.hours.map(x=>{const o=off[x[0]]||[0,0,0];return[x[0],x[1]+(o[1]||0),x[2]==null?null:x[2]+(o[2]||0)]});
  const meas=hrs.filter(x=>x[2]!=null);if(!meas.length)return`<p class="ltmuted">Für heute gibt es noch keine Messwerte. Die Quelle meldet etwa 3 Stunden später.</p>${P.yesterday?`<p class="ltexp">Gestern lag Wind gesamt ${sg((P.yesterday.wind_onshore.act_gwh+P.yesterday.wind_offshore.act_gwh)/((P.yesterday.wind_onshore.fc_gwh+P.yesterday.wind_offshore.fc_gwh)||1)*100-100)} % neben der Prognose.</p>`:""}`;
  const [w,h]=chartWH(110),mx=Math.max(1000,...hrs.map(x=>Math.max(x[1],x[2]||0)))*1.1,xx=i=>4+i*(w-8)/23,yy=v=>h-18-(h-30)*v/mx;
  const ln=(k,st)=>{const p=hrs.map(x=>x[k]==null?null:`${xx((x[0]-d0)/3600).toFixed(1)},${yy(x[k]).toFixed(1)}`).filter(Boolean);return p.length>1?`<polyline points="${p.join(" ")}" style="fill:none;${st}"/>`:""};
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Wind heute: Prognose und Messung">${ln(1,`stroke:#9aa6b4;stroke-width:2;stroke-dasharray:6 5`)}${ln(2,`stroke:${K.cyan};stroke-width:2.6`)}`;
  [0,6,12,18].forEach(i=>s+=`<text x="${xx(i).toFixed(1)}" y="${h-4}" class="lax" text-anchor="${i?"middle":"start"}">${i} Uhr</text>`);
  s+=`<text x="${w-2}" y="12" class="lax" text-anchor="end">${f(mx/1100)} GW</text></svg>`;
  const row=x=>{const d=x.act_gwh-x.fc_gwh,p=x.fc_gwh?100*d/x.fc_gwh:0;return `<div class="ltr"><span>${e(x.name)}</span><b>${x.h?`Ø ${f(x.act_gwh/x.h,1)} GW`:`${f(x.act_gwh,1)} GWh`}</b><em style="color:${Math.abs(p)>=15?K.yellow:"inherit"}">${sg(p)} % zur Prognose</em></div>`};
  const Y=P.yesterday,yw=Y&&Y.wind_onshore?(Y.wind_onshore.act_gwh+Y.wind_offshore.act_gwh)/(Y.wind_onshore.fc_gwh+Y.wind_offshore.fc_gwh||1)*100-100:null;
  return `<div class="ltleg"><span><i class="ltdash"></i>Wind: Prognose vom Vortag</span><span><i style="background:${K.cyan}"></i>Wind: gemessen</span></div>${s}
    ${["wind_onshore","wind_offshore","solar","load"].map(k=>row(T[k])).join("")}
    ${yw!=null?`<div class="ltr"><span>Gestern Wind gesamt</span><b>${sg(yw)} %</b><em>zur Prognose</em></div>`:""}${staleNote(P)}
    <p class="ltexp">Weicht der Wind stark ab, springen Gaskraftwerke, Speicher oder Import ein.</p><p class="ltfoot">Heute bis ${hm(meas[meas.length-1][0]+3600)} Uhr. Quelle: Energy-Charts (Fraunhofer ISE).</p>`}

function t24Info(){const E=D.ev,L=E&&E.events;if(!L)return`<p class="ltmuted">Ereignisse werden gesammelt.</p>`;if(!L.length)return`<p class="ltmuted">Keine auffälligen Ereignisse in den letzten 24 Stunden.</p>`;
  const col={freq:K.yellow,fc:K.cyan,price:"#b59cf0",neg:K.green},[w]=chartWH(60),h=52,xx=t=>8+(w-16)*(t-E.from)/(E.to-E.from);
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" style="height:auto" role="img" aria-label="Zeitstrahl der letzten 24 Stunden"><line x1="8" x2="${w-8}" y1="22" y2="22" style="stroke:#3a4757;stroke-width:3;stroke-linecap:round"/>`;
  for(let t=Math.ceil(E.from/21600)*21600;t<E.to;t+=21600){const X=xx(t);s+=`<line x1="${X.toFixed(1)}" x2="${X.toFixed(1)}" y1="16" y2="28" style="stroke:#3a4757"/>`+(X>24&&X<w-40?`<text x="${X.toFixed(1)}" y="${h-4}" class="lax" text-anchor="middle">${hm(t)}</text>`:"")}
  L.forEach(x=>s+=`<circle cx="${xx(x.t).toFixed(1)}" cy="22" r="6" style="fill:${col[x.kind]||K.dim};stroke:#0d141c;stroke-width:2"/>`);
  s+=`<text x="${w-8}" y="10" class="lax" text-anchor="end">jetzt</text></svg>`;
  return s+L.slice(-7).reverse().map(x=>`<div class="ltr"><span><i class="ltsq" style="background:${col[x.kind]||K.dim}"></i>${e(x.text)}</span><b>${hm(x.t)}</b><em></em></div>`).join("")+
    `<div class="ltleg" style="margin-top:6px"><span><i style="background:${K.yellow}"></i>Frequenz</span><span><i style="background:${K.cyan}"></i>Wind/Sonne ≠ Prognose</span><span><i style="background:#b59cf0"></i>Börsenpreis</span><span><i style="background:${K.green}"></i>negative Preise</span></div><p class="ltfoot">Aus den Messwerten des Pi und öffentlichen Daten.</p>`}

function pumpInfo(){const P=D.pump,S=P&&P.series;if(!S||!S.length)return`<p class="ltmuted">Pumpspeicher-Werte fehlen gerade.</p>`;
  const [w,h]=chartWH(110),mx=Math.max(1000,...S.map(x=>Math.max(x[1],x[2]))),y0=(h-18)/2,sc=(y0-6)/mx,bw=(w-8)/S.length;
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Pumpspeicher 24 Stunden"><line x1="0" x2="${w}" y1="${y0}" y2="${y0}" style="stroke:${K.line}"/>`;
  S.forEach((x,i)=>{const x0=4+i*bw;if(x[1]>0)s+=`<rect x="${x0.toFixed(1)}" y="${(y0-x[1]*sc).toFixed(1)}" width="${Math.max(1,bw-.6).toFixed(1)}" height="${(x[1]*sc).toFixed(1)}" style="fill:${K.green}"/>`;
    if(x[2]>0)s+=`<rect x="${x0.toFixed(1)}" y="${y0.toFixed(1)}" width="${Math.max(1,bw-.6).toFixed(1)}" height="${(x[2]*sc).toFixed(1)}" style="fill:#b59cf0"/>`;
    if(i%24==0)s+=`<text x="${x0.toFixed(1)}" y="${h-4}" class="lax">${hm(x[0])}</text>`});
  s+=`<text x="${w-2}" y="12" class="lax" text-anchor="end">${f(mx/1000,1)} GW</text></svg>`;
  const now=P.now_mw,lt=P.series[P.series.length-1][0],st=`zuletzt ${hm(lt)} Uhr: `+(now>100?`erzeugt ${gw(now)}`:now<-100?`pumpt ${gw(-now)}`:"Stillstand");
  return `<div class="ltwx"><b style="color:${P.delta_gwh>=0?K.green:K.yellow}">≈ ${f(Math.abs(P.delta_gwh))} GWh ${P.delta_gwh>=0?"voller":"leerer"}</b><span>als vor 24 Stunden (geschätzt) · ${st}</span></div>
    <div class="ltleg"><span><i style="background:${K.green}"></i>↑ Strom erzeugt</span><span><i style="background:#b59cf0"></i>↓ Wasser hochgepumpt</span></div>${s}
    <div class="ltr"><span>Erzeugt / gepumpt in 24 h</span><b>${f(P.turb_gwh,1)} / ${f(P.pump_gwh,1)} GWh</b><em></em></div>
    <div class="ltr"><span>Alle Pumpspeicher fassen</span><b>≈ ${f(P.cap_gwh)} GWh</b><em>≈ 6 h volle Leistung</em></div>
    <p class="ltexp">Pumpspeicher pumpen Wasser bergauf, wenn Strom übrig ist, und machen später wieder Strom daraus. Etwa 75 % kommen zurück.</p><p class="ltfoot">Füllstand wird nicht veröffentlicht, nur geschätzt. Quelle: Energy-Charts (Fraunhofer ISE).</p>`}

function lngInfo(){const G=D.lng,L=G&&G.latest;if(!L&&G&&G.nokey)return`<p class="ltmuted">Für die LNG-Daten braucht es einen eigenen Schlüssel von alsi.gie.eu. Sobald er eingetragen ist, erscheint hier die Einspeisung der Terminals.</p>`;if(!L)return staleNote(G)||`<p class="ltmuted">LNG-Daten werden geladen.</p>`;
  const S=G.series||[],[w,h]=chartWH(100),mx=Math.max(100,...S.map(x=>x[1]))*1.1,xx=i=>4+i*(w-8)/Math.max(1,S.length-1),yy=v=>h-18-(h-30)*v/mx;
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="LNG-Einspeisung 90 Tage"><polyline points="${S.map((x,i)=>`${xx(i).toFixed(1)},${yy(x[1]).toFixed(1)}`).join(" ")}" style="fill:none;stroke:${K.gas};stroke-width:2.4"/>`;
  [0,Math.floor(S.length/2),S.length-1].forEach(i=>S[i]&&(s+=`<text x="${xx(i).toFixed(1)}" y="${h-4}" class="lax" text-anchor="${i?i==S.length-1?"end":"middle":"start"}">${new Date(S[i][0]).toLocaleDateString("de-DE",{day:"numeric",month:"numeric"})}</text>`));
  s+=`<text x="${w-2}" y="12" class="lax" text-anchor="end">${f(mx)} GWh/Tag</text><text x="${w-2}" y="${h-21}" class="lax" text-anchor="end">0</text></svg>`;
  return `<div class="ltwx"><b style="color:${K.gas}">${f(L.sendout_gwh)} GWh am Tag</b><span>Gas aus LNG-Terminals am ${new Date(L.day).toLocaleDateString("de-DE",{day:"numeric",month:"numeric"})} · Ø 30 Tage ${f(G.avg30_gwh)} GWh</span></div>${s}
    ${L.full_pct!=null?`<div class="ltr"><span>Tanks an den Terminals</span><b>${f(L.full_pct)} % voll</b><em></em></div>`:""}
    <div class="ltr"><span>Zum Vergleich: Gasverbrauch Deutschland</span><b>≈ 2.300 GWh</b><em>am Tag im Jahresmittel</em></div>${staleNote(G)}
    <p class="ltexp">Flüssiggas kommt per Schiff, vor allem aus den USA, und wird an der Küste ins Netz gespeist. Seit 2022 ersetzt es einen Teil des russischen Pipeline-Gases.</p><p class="ltfoot">Quelle: GIE ALSI (Gas Infrastructure Europe).</p>`}

function dichInfo(){const S0=sumNow(),c=typeof CFG!="undefined"&&CFG;if(!S0||!c||!c.tariff)return`<p class="ltmuted">Hausdaten fehlen gerade.</p>`;
  const hf=houseFlows(S0.flow),L=Math.max(1,hf.L),net=Math.max(0,1-(hf.s2h+hf.b2h)/L),fix=c.tariff.fixed.ct_kwh,feed=(c.feed_in&&c.feed_in.ct_kwh)||0,now=net*fix+(1-net)*feed;
  const d=c.tariff.dynamic,sp=priceNow(),dyn=d&&sp!=null?(sp+d.netzentgelt+d.umlagen+d.konzessionsabgabe+d.stromsteuer+(d.marge||0))*(1+d.mwst/100):null;
  const dev=[["🧺","Wäsche waschen",0.9],["🍽️","Geschirrspüler",1.0],["🍰","Backofen 1 Stunde",1.2]];
  const pl=D.plan&&D.plan.series||[],t0=Date.now()/1000,fut=pl.filter(x=>x.t>=t0&&x.t<t0+86400);let best=null;
  for(let i=0;i+12<=fut.length;i++){const sm=fut.slice(i,i+12).reduce((a,x)=>a+(x.pv||0),0);if(!best||sm>best.s)best={s:sm,t:fut[i].t}}
  return `<div class="ltwhy" style="border-color:${net<.3?K.green:K.yellow}"><small>Deine Kilowattstunde kostet gerade</small><b style="color:${net<.3?K.green:K.yellow}">${f(now,1)} ct · ${pct(1-net,1)} % aus Sonne und Akku</b></div>
    ${dev.map(x=>`<div class="ltr"><span>${x[0]} ${x[1]} (${f(x[2],1)} kWh)</span><b>${f(x[2]*now,0)} ct</b><em>nur Netz: ${f(x[2]*fix,0)} ct</em></div>`).join("")}
    ${dyn!=null?`<div class="ltr"><span>Mit dynamischem Tarif jetzt</span><b>${f(dyn,1)} ct/kWh</b><em>dein Tarif: ${f(fix,2)} ct</em></div>`:""}
    ${best&&best.s>=1?`<div class="ltr"><span>Beste Zeit für Geräte</span><b>ab ${hm(best.t)} Uhr</b><em>≈ ${f(best.s,1)} kWh Sonne in 3 h</em></div>`:`<p class="ltexp">In den nächsten 24 Stunden kommt kaum Sonne. Große Geräte laufen dann aus Akku oder Netz.</p>`}
    <p class="ltfoot">Sonnen- und Akkustrom rechnen wir mit der entgangenen Einspeisevergütung (${f(feed,2)} ct). Netzstrom mit deinem Festpreis ${e(c.tariff.fixed.name)}.</p>`}

function lastInfo(){const ld=D.live&&D.live.load,n=D.mix&&D.mix.now,fr=D.live&&D.live.freq;if(!ld||!n)return`<p class="ltmuted">Daten fehlen gerade.</p>`;
  const wind=n.mw.Wind||0,hz=fr&&fr.length?fr[fr.length-1][1]:50,imp=saldoNow()||0,cl=v=>Math.max(0,Math.min(1,v));
  const F=[["Verbrauch",cl(ld/75000),30,`${gw(ld)} von rund 75 GW Winter-Höchstlast`],["Wind (muss nach Süden)",cl(wind/ld/0.6),30,`${gw(wind)} Wind = ${pct(wind,ld)} % des Verbrauchs`],
    ["Frequenz",cl(Math.abs(hz-50)*1000/50),20,`${f(hz,3)} Hz`],["Grenzflüsse",cl(Math.abs(imp)/15000),20,`${imp>=0?"Import":"Export"} ${gw(Math.abs(imp))}, ${flowStand().replace(/ \(.*\)/,"")}`]];
  const sc=Math.round(F.reduce((a,x)=>a+x[1]*x[2],0)),lv=sc<35?["ruhig",K.green]:sc<60?["normal",K.cyan]:sc<80?["angespannt",K.yellow]:["hoch",K.red];
  return `<div class="ltwhy" style="border-color:${lv[1]}"><small>Netzbelastung Deutschland, eigene Schätzung</small><b style="color:${lv[1]}">${sc} von 100 Punkten · ${lv[0]}</b></div>
    ${F.map(x=>`<div class="ltu"><span>${x[0]}</span><div class="ltut"><i style="width:${100*x[1]}%;background:${lv[1]}"></i></div><b>${Math.round(x[1]*x[2])} von ${x[2]}</b><em>${e(x[3])}</em></div>`).join("")}
    <p class="ltfoot">Kein offizieller Wert: vier Messwerte, gewichtet zu einer Zahl (Verbrauch und Nord-Süd-Wind je 30, Frequenz und Grenzflüsse je 20). Engpässe einzelner Leitungen veröffentlichen die Netzbetreiber nicht live.</p>`}

function jumpLine(){const el=q("#ltfj"),H=D.jump&&D.jump.hours,z=H&&H[H.length-1];if(el)el.textContent=z?`Stundenwechsel ${hm(z.hour)} Uhr: ${sg(z.dev50_mhz)} mHz${z.recovery_s!=null?`, nach ${f(z.recovery_s)} s ruhig`:""}`:""}
/* ---------- Nacht 21.12.: Ausbau gegen Ziel, CO₂ Europa, Netzqualität, Preis-Spanne ---------- */
function ausbauInfo(){const B=D.stor&&D.stor.build;if(!B)return staleNote(D.stor)||`<p class="ltmuted">Ausbaudaten werden geladen.</p>`;
  const nm={solar:["☀️ Solar",K.yellow],won:["🌬️ Wind an Land",K.cyan],woff:["🌊 Wind auf See","#5b8def"]};
  const rows=Object.keys(nm).map(k=>{const R=B[k],act=R.filter(x=>x[1]!=null),z=act[act.length-1],prev=act[act.length-2],goal=R.find(x=>x[0]==2030),G=goal&&goal[2];
    if(!G||!z)return"";const pp=R.filter(x=>x[2]!=null),p0=pp.filter(x=>x[0]<=z[0]).pop(),p1=pp.find(x=>x[0]>=z[0]);
    const plv=p0&&p1?(p0[0]==p1[0]?p0[2]:p0[2]+(p1[2]-p0[2])*(z[0]-p0[0])/(p1[0]-p0[0])):null,pl=plv!=null?[z[0],null,plv]:null;
    // Stand jetzt gegen den Plan von heute (anteilig im Jahr), Tempo aus dem letzten vollen Jahr, Restzeit bis Ende 2030
    const now=new Date(),yr=now.getFullYear(),frac=(now-new Date(yr,0,1))/(new Date(yr+1,0,1)-new Date(yr,0,1)),run=z[0]==yr;
    const pPrev=pp.find(x=>x[0]==z[0]-1);if(pl&&run&&pPrev)pl[2]=pPrev[2]+(pl[2]-pPrev[2])*frac;
    const left=2031-(yr+frac),need=left>0?Math.max(0,G-z[1])/left:null,full=run?act.slice(0,-1):act,f1=full[full.length-1],f0=full[full.length-2];
    const last=f1&&f0?f1[1]-f0[1]:null,cur=run&&prev?z[1]-prev[1]:null;
    const st=pl?(z[1]>=pl[2]?["vor dem Plan",K.green]:["hinter dem Plan",K.red]):["",K.dim],tempo=need!=null&&last!=null?(last>=need?["Tempo reicht",K.green]:["Tempo zu langsam",K.red]):null;
    return `<div class="ltbuild"><div class="ltbh"><span>${nm[k][0]}</span><b>${f(z[1],1)} GW</b><em style="color:${st[1]}">${st[0]}</em>${tempo?`<em style="color:${tempo[1]}">${tempo[0]}</em>`:""}</div>
      <div class="ltbt"><i style="width:${Math.min(100,100*z[1]/G)}%;background:${nm[k][1]}"></i>${pl?`<s style="left:${Math.min(100,100*pl[2]/G)}%" title="Plan ${z[0]}"></s>`:""}</div>
      <small>Ziel 2030: ${f(G)} GW${pl?` · Plan heute: ${f(pl[2])} GW`:""}${last!=null?` · Zubau ${f1[0]}: ${sgn(last)}${f(Math.abs(last),1)} GW`:""}${cur!=null?` · ${z[0]} bisher: ${sgn(cur)}${f(Math.abs(cur),1)} GW`:""}${need!=null?` · nötig ${f(need,1)} GW/Jahr`:""}</small></div>`});
  return rows.join("")+`<div class="ltleg" style="margin-top:6px"><span><i class="ltmark"></i>Plan für heute</span></div>
    <p class="ltfoot">Ziele laut EEG 2023 und Windenergie-auf-See-Gesetz. Werte ${B.solar.filter(x=>x[1]!=null).pop()[0]} vorläufig. Quelle: Energy-Charts (Fraunhofer ISE).</p>`}

/* Eingespeist statt installiert (Nutzer 23.12.): zählt, was im Jahresmittel wirklich ins Netz kommt; die installierte
   Leistung steht nur als Vergleich daneben. Anzahl Anlagen: feste Werte aus web/fakten.py (wea_anzahl, pv_anlagen). */
const WKA={land:29226,see:1680,stand:"Ende 2025",pv:4.8};
// Ø installiert in einem Jahr = Mittel aus Jahresanfang (Vorjahresende) und Jahresende; ohne Vorjahr das Jahresende
// (überschätzt dann leicht, kommt praktisch nicht vor: Leistungsdaten reichen bis 2014 zurück)
function capAvg(C,y,k){const a=C.find(x=>x.year==y-1),b=C.find(x=>x.year==y);return b?(a?(a[k]+b[k])/2:b[k]):null}
function einspRows(){const F=D.facts,Y=F&&F.years,C=D.stor&&D.stor.cap;if(!Y||!C||!C.length)return[];
  return Y.filter(y=>y.wind_gw!=null).map(y=>({year:y.year,days:y.days,wind:y.wind_gw,solar:y.solar_gw,cw:capAvg(C,y.year,"wind"),cs:capAvg(C,y.year,"solar"),cd:C.every(c=>c.solar_dc!=null)?capAvg(C,y.year,"solar_dc"):null})).filter(r=>r.cw&&r.cs)}
function einspInfo(){const R=einspRows();if(R.length<2)return staleNote(D.stor)||`<p class="ltmuted">Daten werden geladen.</p>`;
  const yNow=new Date().getFullYear(),z=R.filter(r=>r.year<yNow).pop()||R[R.length-1],cur=R[R.length-1],[w,h]=chartWH(120);
  const big=(ic,l,v,c,col,n,x)=>`<div class="ltbuild"><div class="ltbh"><span>${ic} ${l} ${z.year}</span><b style="color:${col}">Ø ${f(v,1)} GW</b><em>eingespeist</em></div>
    <div class="ltbt"><i style="width:${Math.min(100,100*v/c)}%;background:${col}"></i></div>
    <small>von Ø ${f(c)} GW installiert${x||""} = <b>${f(100*v/c)} %</b> · ${n}${z.days<360?` · nur ${z.days} Tage mit Daten`:""}</small></div>`;
  const mx=Math.max(...R.map(r=>Math.max(r.cw,r.cs))),bw=(w-34)/R.length,yy=v=>6+(h-24)*(1-v/mx),narrow=bw<30;
  let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Installierte und eingespeiste Leistung Wind und Solar je Jahr">`;
  [0,50,100,150].filter(v=>v<mx).forEach(v=>s+=`<line x1="30" x2="${w}" y1="${yy(v).toFixed(1)}" y2="${yy(v).toFixed(1)}" style="stroke:#1a2532"/><text x="26" y="${(yy(v)+4).toFixed(1)}" class="lax" text-anchor="end">${v}</text>`);
  R.forEach((r,i)=>{const x=32+i*bw,b=(bw-4)/2;
    [[r.cw,r.wind,K.cyan],[r.cs,r.solar,K.yellow]].forEach(([c,v,col],j)=>{const xx=(x+1+j*b).toFixed(1),bb=Math.max(1,b-1).toFixed(1);
      s+=`<rect x="${xx}" y="${yy(c).toFixed(1)}" width="${bb}" height="${(yy(0)-yy(c)).toFixed(1)}" style="fill:${col};fill-opacity:.16;stroke:${col};stroke-opacity:.45"/>`+
         `<rect x="${xx}" y="${yy(v).toFixed(1)}" width="${bb}" height="${(yy(0)-yy(v)).toFixed(1)}" style="fill:${col}"/>`});
    if(!narrow||i%2==0||i==R.length-1)s+=`<text x="${(x+bw/2).toFixed(1)}" y="${h-5}" class="lax" text-anchor="middle">${narrow?"'"+String(r.year).slice(2):r.year}${r.year==yNow?"*":""}</text>`});
  s+=`</svg>`;
  return big("🌬️","Wind",z.wind,z.cw,K.cyan,`${f(WKA.land+WKA.see)} Windräder (${WKA.stand})`)+big("☀️","Solar",z.solar,z.cs,K.yellow,`${f(WKA.pv,1)} Mio. Anlagen (${WKA.stand})`,z.cd&&D.stor.cap[0].solar_kind!="dc"?` (Wechselrichter; Module ${f(z.cd)} GW)`:"")+s+
    `<div class="ltleg"><span><i style="background:${K.cyan};opacity:.3"></i>installiert (GW)</span><span><i style="background:${K.cyan}"></i>Wind eingespeist Ø</span><span><i style="background:${K.yellow}"></i>Solar eingespeist Ø</span>${cur.year!=z.year?`<span>* ${cur.year} bisher: Wind Ø ${f(cur.wind,1)}, Solar Ø ${f(cur.solar,1)} GW</span>`:""}</div>
    <p class="ltfoot">Ø = Jahresmenge ÷ Stunden mit Daten. Eingespeist = öffentliches Netz (SMARD, Energy-Charts); selbst verbrauchter Dachstrom zählt nicht mit. Installiert = Mittel aus Jahresanfang und -ende (Energy-Charts aus dem Marktstammdatenregister, Solar = ${(D.stor.cap[0]||{}).solar_kind=="dc"?"Modulleistung, Wechselrichter fehlen in der Quelle":"Wechselrichterleistung"}). Die volle Leistung wird nur bei starkem Wind bzw. Mittagssonne erreicht, deshalb ist der Durchschnitt so viel kleiner. Anlagenzahl: FA Wind und Solar, WindGuard, Destatis.</p>`}

function euInfo(){const E=D.eu,R=E&&E.rows;if(!R||!R.length)return`<p class="ltmuted">Ländervergleich wird geladen.</p>`;
  const eu=R.find(x=>x.cc=="eu"&&x.complete),rows=R.filter(x=>x.cc!="eu"&&(x.complete||x.cc=="de")),mx=Math.max(...rows.map(x=>x.g_kwh),100),de=rows.findIndex(x=>x.cc=="de");
  const cmp=innerWidth>=1100&&innerHeight<=950,show=rows.filter((x,i)=>i<(cmp?3:4)||i>=rows.length-(cmp?1:3)||x.cc=="de");
  const col=g=>g<150?K.green:g<350?K.yellow:K.red;
  return `<div class="ltwhy" style="border-color:${col(rows[de]&&rows[de].g_kwh)}"><small>Letzte 30 Tage, CO₂ je Kilowattstunde erzeugtem Strom (Platz 1 = am wenigsten)</small><b style="color:${col(rows[de]&&rows[de].g_kwh)}">${de<0?"Deutschland fehlt gerade":`Deutschland: ${f(rows[de].g_kwh)} g · Platz ${de+1} von ${rows.length}`}</b></div>
    ${show.map(x=>`<div class="ltu${x.cc=="de"?" ltde":""}"><span>${e(x.name)}</span><div class="ltut"><i style="width:${100*x.g_kwh/mx}%;background:${col(x.g_kwh)}"></i></div><b>${f(x.g_kwh)} g</b><em>Wind+Solar ${f(x.ws)} % · Kernkraft ${f(x.nuclear)} %</em></div>`).join("")}
    <p class="ltfoot">${eu?`EU gesamt: ${f(eu.g_kwh)} g. `:""}Verglichen mit den Nachbarn, Italien und Spanien. Direkte Emissionen im Kraftwerk. Wenig CO₂ haben Länder mit viel Wasserkraft oder Kernkraft. Importe sind nicht eingerechnet. Quelle: Energy-Charts (ENTSO-E), Umweltbundesamt-Faktoren.</p>`}

function fqInfo(){const Q=D.fq;if(!Q||!Q.n)return`<p class="ltmuted">Frequenzmessung von heute fehlt noch.</p>`;
  const ok=Q.in50_pct;return `<div class="ltwx"><b style="color:${ok>=95?K.green:ok>=90?K.yellow:K.red}">${f(ok,1)} %</b><span>der Zeit heute innerhalb ±0,05 Hz, gemessen an deinem Hausanschluss</span></div>
    <div class="ltr"><span>Minuten außerhalb ±0,05 Hz</span><b>${f(Q.out50_min)} min</b><em>von ${f(Q.minutes)} min</em></div>
    <div class="ltr"><span>Minuten außerhalb ±0,1 Hz</span><b>${f(Q.out100_min)} min</b><em>${Q.out100_min?"deutliche Abweichung":"keine"}</em></div>
    <div class="ltr"><span>Tiefster Wert</span><b>${f(Q.min[1],3)} Hz</b><em>${hm(Q.min[0])} Uhr</em></div>
    <div class="ltr"><span>Höchster Wert</span><b>${f(Q.max[1],3)} Hz</b><em>${hm(Q.max[0])} Uhr</em></div>
    <p class="ltexp">Die Frequenz zeigt, ob Erzeugung und Verbrauch in ganz Europa im Gleichgewicht sind. Ab 49,8 Hz wird es ernst, ab 49,0 Hz werden Verbraucher abgeschaltet.</p>
    <p class="ltfoot">Eigene Messung des Wechselrichters alle 2 Sekunden.</p>`}

function spreadInfo(){const a=(D.price&&D.price.slots||[]).filter(x=>x.spot!=null).sort((x,y)=>x.t-y.t);if(a.length<8)return`<p class="ltmuted">Noch keine Preise.</p>`;
  const dt=Math.max(.25,(a[1].t-a[0].t)/3600),n=Math.max(1,Math.round(2/dt)),slot=dt<1?"Viertelstunde":"Stunde";
  const lo=a.reduce((m,x)=>x.spot<m.spot?x:m),hi=a.reduce((m,x)=>x.spot>m.spot?x:m),neg=a.filter(x=>x.spot<0).length*dt;
  const blk=[];for(let i=0;i+n<=a.length;i++)blk.push({t:a[i].t,v:a.slice(i,i+n).reduce((s,x)=>s+x.spot,0)/n});
  let best=null;for(let i=0;i<blk.length;i++)for(let j=i+n;j<blk.length;j++){const g=blk[j].v*.85-blk[i].v;if(!best||g>best.g)best={g,b:blk[i],s:blk[j]}}
  return `<div class="ltwx"><b style="color:${K.cyan}">${f(hi.spot-lo.spot,1)} ct</b><span>Preis-Spanne heute an der Börse</span></div>
    <div class="ltr"><span>Billigste ${slot}</span><b>${f(lo.spot,1)} ct/kWh</b><em>${hm(lo.t)} Uhr</em></div>
    <div class="ltr"><span>Teuerste ${slot}</span><b>${f(hi.spot,1)} ct/kWh</b><em>${hm(hi.t)} Uhr</em></div>
    ${best&&best.g>0?`<div class="ltr"><span>Großspeicher, 2 h laden ab ${hm(best.b.t)}, verkaufen ab ${hm(best.s.t)} Uhr</span><b>≈ ${f(best.g*10)} €/MWh</b><em></em></div>`:`<div class="ltr"><span>Großspeicher heute</span><b>lohnt kaum</b><em>Spanne zu klein</em></div>`}
    ${neg?`<div class="ltr"><span>Stunden mit negativem Preis</span><b>${f(neg,1)} h</b><em></em></div>`:""}
    <p class="ltexp">Je größer die Spanne, desto mehr lohnen sich Speicher, die billig laden und teuer zurückgeben. Große Spannen zeigen auch: Strom ist zeitweise knapp und zeitweise übrig.</p>
    <p class="ltfoot">Day-Ahead-Börse DE-LU. Speicher-Rechnung vereinfacht: erst laden, dann verkaufen, 85 % kommen zurück, ohne Netzentgelte und Verschleiß.</p>`}

function staleNote(x){return x&&x.stale?`<p class="ltstale">⚠️ Quelle gerade nicht erreichbar${x.as_of?`, Stand ${new Date(x.as_of*1000).toLocaleString("de-DE",{day:"numeric",month:"numeric",hour:"2-digit",minute:"2-digit"})} Uhr`:""}. Neuer Versuch läuft automatisch.</p>`:""}
/* ---------- Kennzahlen oben ---------- */
function genNow(){const n=D.mix&&D.mix.now;return n?Object.values(n.mw).reduce((a,b)=>a+b,0):null}
function wsNow(){const n=D.mix&&D.mix.now;return n?(n.mw.Wind||0)+(n.mw.Solar||0):null}
function dw(){return D.flows&&D.flows.fallback?"Gestern":"Heute"}
function flowStand(){const t=D.flows&&D.flows.now&&D.flows.now.t;if(!t)return"Grenzflüsse gerade ohne Daten";const old=Date.now()/1e3-t>6*3600,dd=new Date(t*1e3).toDateString()!=new Date().toDateString();return `${old?"⚠️ ":""}Stand ${dd?new Date(t*1e3).toLocaleDateString("de-DE",{day:"numeric",month:"numeric"})+" ":""}${hm(t)} Uhr (Quelle meldet 2–4 h später)`}
function saldoNow(){const s=D.flows&&D.flows.now&&D.flows.now.sum;return s==null?null:s}
function priceNow(){const p=D.price&&D.price.now;return p?p.spot:null}
function hourly(slots){const by={};(slots||[]).forEach(x=>{if(x.spot!=null){const h=Math.floor(x.t/3600)*3600;(by[h]=by[h]||[]).push(x.spot)}});
  return Object.keys(by).map(Number).sort((a,b)=>a-b).map(t=>({t,v:by[t].reduce((a,b)=>a+b,0)/by[t].length}))}
function cheapest(hrs,n){let best=null;for(let i=0;i+n<=hrs.length;i++){let v=0;for(let j=0;j<n;j++)v+=hrs[i+j].v;v/=n;if(!best||v<best.v)best={t:hrs[i].t,v}}return best}
function ampel(){const ws=wsNow(),ld=D.live&&D.live.load||genNow();if(ws==null||!ld)return null;const p=100*ws/ld;
  return {p,c:p>=60?K.green:p>=30?K.yellow:K.red,w:p>=60?"Grün":p>=30?"Gelb":"Rot"}}

function topBar(){const a=ampel(),s=saldoNow(),p=priceNow(),bru=D.price&&D.price.now?D.price.now.dyn:null,fx=(D.price&&D.price.fixed)||28,now=new Date();
  return `<div class="lttop"><div class="ltbrand"><b>Energie</b><span>live · Haus und Netz</span></div>
    ${a?`<div class="ltchip" style="border-color:${a.c}"><i style="background:${a.c}"></i>Stromampel ${a.w}</div>`:""}
    ${s!=null?`<div class="ltchip"><i style="background:${s>0?"#a78bfa":K.green}"></i>${s>0?"Import":"Export"} ${f(Math.abs(s)/1000,1)} GW</div>`:""}
    ${bru!=null?`<div class="ltchip" title="Endpreis brutto bei dir (dynamischer Tarif); Börse netto ${f(p,1)} ct/kWh"><i style="background:${bru<=fx*.85?K.green:bru>fx?K.red:K.yellow}"></i>Strom brutto ${f(bru,1)} ct/kWh</div>`:p!=null?`<div class="ltchip"><i style="background:${p<=5?K.green:p>=15?K.red:K.yellow}"></i>Börse netto ${f(p,1)} ct/kWh</div>`:""}
    <div class="ltticker" id="ltticker">${e((S.pausedT&&S.tkTxt)||ticker()[0]||"")}</div>${pbtn("data-ltpauset",S.pausedT,"Laufschrift")}
    <div class="ltclock"><span id="ltdate">${now.toLocaleDateString("de-DE",{weekday:"long",day:"numeric",month:"long"})}</span><b id="ltclock">${now.toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"})}</b></div></div>`}

function ticker(){const out=[],d=D.flows,t=d&&d.total,n=D.mix&&D.mix.now;
  if(t&&t.imp)out.push(`${dw()} ${gwA(t.nuclear,d)} Kernkraft-Strom rechnerisch im Import (${pct(t.nuclear,t.imp)} % des Imports)`);
  if(t&&t.coal)out.push(`${dw()} ${gwA(t.coal,d)} Kohlestrom rechnerisch im Import`);
  if(d&&d.countries){const top=d.countries.filter(r=>r.net>0).sort((a,b)=>b.net-a.net)[0];if(top)out.push(`Größter Lieferant ${dw().toLowerCase()}: ${NAME[top.cc]} mit ${gwA(top.net,d)}`)}
  const hrs=hourly(D.price&&D.price.slots),b=hrs.length>=3&&cheapest(hrs,3);if(b)out.push(`Günstigste 3 Stunden heute: ${hm(b.t)}–${hm(b.t+3*3600)} Uhr, Ø ${f(b.v,1)} ct/kWh`);
  if(n)out.push(`Wind ${gw(n.mw.Wind||0)} · Solar ${gw(n.mw.Solar||0)} · Gas ${gw(n.mw.Gas||0)} · Kohle ${gw((n.mw.Braunkohle||0)+(n.mw.Steinkohle||0))}`);
  const L=D.lows&&D.lows.runs&&D.lows.runs[0];if(L)out.push(`Längste Dunkelflaute seit 2015: ${L.days} Tage ab ${new Date(L.from+"T12:00").toLocaleDateString("de-DE")}`);
  return out}

function kpis(){const ld=D.live&&D.live.load,g=genNow(),s=saldoNow(),p=priceNow(),bru=D.price&&D.price.now?D.price.now.dyn:null,fx=(D.price&&D.price.fixed)||28,ws=wsNow(),hrs=hourly(D.price&&D.price.slots),b=hrs.length>=3&&cheapest(hrs,3);
  const sp=hrs.length>1?spark(hrs.map(x=>x.v),p):"";
  return `<div class="ltkpis">
    <div class="ltp ltk"><h3>Verbrauch Deutschland</h3><div class="ltbig">${ld?f(ld/1000,1):"–"}<small> GW</small></div>
      <p>Erzeugung ${g?gw(g):"–"}</p></div>
    <div class="ltp ltk" title="Endpreis brutto mit dynamischem Tarif bei dir: Börsenpreis + Netzentgelt + Umlagen + Konzessionsabgabe + Stromsteuer, dazu 19 % MwSt. Der CO₂-Preis steckt schon im Börsenpreis."><h3>Strom brutto, dynamisch</h3><div class="ltrow"><div class="ltbig" style="color:${bru==null?K.text:bru<=fx*.85?K.green:bru>fx?K.red:K.yellow}">${f(bru,1)}<small> ct/kWh</small></div>${sp}</div>
      <p class="ltnet">Dein Festpreis <b>${f(fx,2)}</b> · Börse netto <b>${f(p,1)}</b></p>
      <p>${b?`Heute günstig ${hourOf(b.t)}–${hourOf(b.t+3*3600)||24} Uhr`:"&nbsp;"}</p></div>
    <div class="ltp ltk"><h3>Wind + Solar</h3><div class="ltbig" style="color:${K.green}">${g&&ws!=null?f(100*ws/g):"–"}<small> % der Erzeugung</small></div>
      <p>${ld&&ws!=null?`= ${f(100*ws/ld)} % des Verbrauchs`:"&nbsp;"}</p>${instLine(ws)}</div></div>`}
// Installiert gegen gerade eingespeist (nur Wind + Solar), Energy-Charts aus dem Marktstammdatenregister, täglich neu
function instGw(){const I=D.stor&&D.stor.inst;if(I&&I.won&&I.solar)return{won:I.won.gw,woff:(I.woff&&I.woff.gw)||0,sol:I.solar.gw,year:I.won.year};
  const c=D.cap&&D.cap.mw;return c&&c.Wind&&c.Solar?{won:null,woff:null,wind:c.Wind/1000,sol:c.Solar/1000,year:D.cap.year}:null}
function instLine(ws){const I=instGw(),n=D.mix&&D.mix.now;if(!I||!n)return"";const wi=I.wind!=null?I.wind:I.won+I.woff,w=(n.mw.Wind||0)/1000,so=(n.mw.Solar||0)/1000;
  return `<p class="ltinst" title="Gerade eingespeist / installiert (Energy-Charts aus dem Marktstammdatenregister, Stand ${I.year}). Solar-Eigenverbrauch auf Dächern ist in der Einspeisung nicht enthalten.">Läuft: Wind <b>${f(w,1)}</b> von ${f(wi)} · Solar <b>${f(so,1)}</b> von ${f(I.sol)} GW</p>`}
function spark(v,now){const w=120,h=40,mn=Math.min(...v),mx=Math.max(...v),r=mx-mn||1,x=i=>i*w/(v.length-1),y=a=>h-3-(a-mn)/r*(h-6);
  const i=Math.min(v.length-1,hourOf(Date.now()/1000));
  return `<svg viewBox="0 0 ${w} ${h}" class="ltspark" aria-hidden="true"><polyline points="${v.map((a,j)=>`${x(j).toFixed(1)},${y(a).toFixed(1)}`).join(" ")}" style="fill:none;stroke:${K.red};stroke-width:2"/>
    <circle cx="${x(i).toFixed(1)}" cy="${y(v[i]).toFixed(1)}" r="3.5" style="fill:#fff"/></svg>`}

function todayStrip(){const m=D.mix,p=D.price;if(!m||!m.hours||!m.hours.length||m.fallback)return"";
  let gen=0,co2=0,val=0,vh=0;const sp={};hourly(p&&p.slots).forEach(x=>sp[x.t]=x.v);
  for(const h of m.hours){const g=Object.values(h.mw).reduce((a,b)=>a+b,0);gen+=g;co2+=g*h.co2;if(sp[h.t]!=null){val+=g*sp[h.t]*10;vh+=g}}
  return `<div class="ltp ltstrip"><span class="lttag">Heute seit 00:00</span><span>Ø <b>${f(m.hours.length?gen/m.hours.length/1000:null,1)}</b> GW Erzeugung</span><span><b>${f(val/1e6,1)}</b> Mio. € Börsenwert</span><span><b>${tons(co2/1000)}</b> CO₂</span><span>Ø <b>${f(vh?val/vh/10:null,1)}</b> ct/kWh</span></div>`}

function genBar(){const n=D.mix&&D.mix.now;if(!n)return"";const tot=Object.values(n.mw).reduce((a,b)=>a+b,0)||1;
  const grp=[["Wind + Solar",["Wind","Solar"],K.green],["Biomasse, Wasser",["Biomasse","Wasser","Pumpspeicher"],"#7ccf5a"],["Fossil & Sonstige",["Gas","Braunkohle","Steinkohle","Sonstige","Kernkraft"],K.gas]];
  let head="",segs="",leg="";
  for(const [lab,ks,col] of grp){const v=ks.reduce((a,k)=>a+(n.mw[k]||0),0);if(v<=0)continue;const w=100*v/tot;
    const one=ks.filter(k=>(n.mw[k]||0)>0).length<2;head+=`<div style="width:${w}%;border-color:${col}"><span>${one?"&nbsp;":w>=22?`${lab} ${f(w)} %`:w>=8?`${f(w)} %`:"&nbsp;"}</span></div>`;
    for(const k of ks){const x=n.mw[k]||0;if(x<=0)continue;const ww=100*x/tot;
      segs+=`<div style="width:${ww}%;background:${cc(k)}" title="${k} ${gw(x)}">${ww>=11?`<span>${k}<b>${f(ww)} %</b></span>`:ww>=5?`<span><b>${f(ww)} %</b></span>`:""}</div>`;
      leg+=`<span><i style="background:${cc(k)}"></i>${k} <b>${gw(x)}</b></span>`}}
  return `<div class="ltp ltgen"><div class="lth"><h3>Erzeugung Deutschland jetzt</h3><span>Stand ${hm(n.t)}–${hm(n.t+3600)} Uhr</span></div>
    <div class="ltgrow"><div class="ltgb"><div class="ltghead">${head}</div><div class="ltgsegs">${segs}</div></div>
</div>
    <div class="ltleg">${leg}</div></div>`}

/* ---------- Netzfrequenz (Tacho + Verlauf, live alle 5 s) ---------- */
const ang=hz=>Math.max(-90,Math.min(90,(hz-50)/.3*90));
function arc(a0,a1,r){const p=a=>[100+r*Math.sin(a*Math.PI/180),100-r*Math.cos(a*Math.PI/180)],s=p(a0),t=p(a1);return `M${s[0].toFixed(1)},${s[1].toFixed(1)} A${r},${r} 0 0 1 ${t[0].toFixed(1)},${t[1].toFixed(1)}`}
function freqPanel(){const segs=[[49.7,49.8,K.red],[49.8,49.95,K.yellow],[49.95,50.05,K.green],[50.05,50.2,K.yellow],[50.2,50.3,K.red]];
  return `<div class="ltp ltfreq"><div class="lth"><h3>Netzfrequenz</h3><button class="ltbtn" data-nhum aria-pressed="${HUM.on}">${HUM.on?"🔊 Brummen an":"🔈 Brummen aus"}</button></div>
    <svg viewBox="0 0 200 118" class="ltgauge" role="img" aria-label="Tacho Netzfrequenz">
      ${segs.map(([a,b,c])=>`<path d="${arc(ang(a),ang(b),82)}" style="fill:none;stroke:${c};stroke-width:11"/>`).join("")}
      ${[49.8,49.9,50.1,50.2].map(v=>{const a=ang(v)*Math.PI/180;return `<text x="${(100+62*Math.sin(a)).toFixed(1)}" y="${(104-62*Math.cos(a)).toFixed(1)}" class="lgt">${f(v,1)}</text>`}).join("")}
      <g id="ltneedle" style="transform:rotate(0deg)"><line x1="100" y1="100" x2="100" y2="44" style="stroke:#fff;stroke-width:3;stroke-linecap:round"/></g><circle cx="100" cy="100" r="6" style="fill:${K.yellow}"/></svg>
    <div class="ltfv"><b id="ltfhz">–</b><small> Hz</small></div><p class="ltfs" id="ltfs">&nbsp;</p><p class="ltfj" id="ltfj"></p><canvas class="ltsine" id="ltsine" aria-label="Drei Phasen des Wechselstroms, Tempo folgt der Netzfrequenz"></canvas>
    <svg viewBox="0 0 300 70" preserveAspectRatio="none" class="ltfline" aria-label="Netzfrequenz letzte 30 Minuten"><line x1="0" x2="300" y1="35" y2="35" style="stroke:${K.line};stroke-dasharray:4 4"/><polyline id="ltfpl" points="" style="fill:none;stroke:#fff;stroke-width:1.6" vector-effect="non-scaling-stroke"/></svg>
    <div class="ltfx"><span>vor 30 min</span><span id="ltfmm">&nbsp;</span><span>jetzt</span></div></div>`}
function updFreq(){const L=D.live,pts=L&&L.freq;if(!pts||!pts.length)return;const cur=pts[pts.length-1][1],dev=(cur-50)*1000;
  const nd=q("#ltneedle");if(nd)nd.style.transform=`rotate(${ang(cur).toFixed(2)}deg)`;
  const hz=q("#ltfhz");if(hz)hz.textContent=f(cur,3);
  const tr=L.freq_trend,st=Math.abs(dev)<10?"Im Gleichgewicht: Erzeugung = Verbrauch":dev>0?(dev>50?"Deutlich mehr Erzeugung als Verbrauch":"Erzeugung leicht über dem Verbrauch"):(dev<-50?"Deutlich weniger Erzeugung als Verbrauch":"Verbrauch leicht über der Erzeugung");
  const fs=q("#ltfs");if(fs)fs.textContent=st+(tr!=null?(Math.abs(tr)<0.05?" · gerade stabil":tr>0?" · steigt gerade":" · fällt gerade"):"");
  const v=pts.map(p=>p[1]),mn=Math.min(...v),mx=Math.max(...v),r=Math.max(.03,Math.abs(mn-50),Math.abs(mx-50)),t0=pts[0][0],t1=pts[pts.length-1][0];
  const pl=q("#ltfpl");if(pl)pl.setAttribute("points",pts.map(p=>`${((p[0]-t0)/(t1-t0||1)*300).toFixed(1)},${(35-(p[1]-50)/r*32).toFixed(1)}`).join(" "));
  const mm=q("#ltfmm");if(mm)mm.textContent=`${f(mn,3)} bis ${f(mx,3)} Hz`;
  if(HUM.on)humSet(cur)}

/* Drehstrom als laufende Sinuskurven (L1, L2, L3). 50 Hz ist zu schnell fürs Auge: gezeigt wird 1/100 des Tempos,
   Abweichungen von 50 Hz werden 20-fach verstärkt, damit man sie sieht. Läuft nur, wenn der Reiter sichtbar ist. */
let SIN={ph:0,t:0,raf:0};
function sineLoop(ts){SIN.raf=0;const c=q("#ltsine");if(!c||view!="netz"||document.hidden)return;
  const dpr=Math.min(2,window.devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight;if(!w||!h){SIN.raf=requestAnimationFrame(sineLoop);return}
  if(c.width!=Math.round(w*dpr)){c.width=Math.round(w*dpr);c.height=Math.round(h*dpr)}
  const g=c.getContext("2d"),dt=SIN.t?Math.min(.1,(ts-SIN.t)/1000):0;SIN.t=ts;
  const pts=D.live&&D.live.freq,hz=pts&&pts.length?pts[pts.length-1][1]:50,sp=(50+(hz-50)*20)/100;SIN.ph+=dt*sp*2*Math.PI;
  g.setTransform(dpr,0,0,dpr,0,0);g.clearRect(0,0,w,h);g.lineWidth=2.2;g.lineCap="round";
  [["#f6c344",0],["#46c6ef",2.094],["#ff6159",4.189]].forEach(([col,o])=>{g.strokeStyle=col;g.globalAlpha=.9;g.beginPath();
    for(let x=0;x<=w;x+=3){const y=h/2-(h*.4)*Math.sin(x/w*4*Math.PI-SIN.ph+o);x?g.lineTo(x,y):g.moveTo(x,y)}g.stroke()});
  g.globalAlpha=1;SIN.raf=requestAnimationFrame(t=>setTimeout(()=>sineLoop(t),25))}
function sineStart(){if(!SIN.raf&&!matchMedia("(prefers-reduced-motion: reduce)").matches)SIN.raf=requestAnimationFrame(sineLoop)}

/* ---------- Infofeld (wechselnd) ---------- */
// Diagramme in echter Pixelbreite zeichnen, damit Schrift überall gleich groß bleibt
function chartWH(h0){const b=q("#ltinb"),w=Math.max(260,Math.round(b&&b.clientWidth||420)),ch=b&&b.clientHeight||0;
  if(FIT_H)return[w,FIT_H];return[w,Math.round(Math.max(h0,Math.min(300,ch>200?ch-110:h0)))]}
function wd(t){const d=new Date(t*1e3),n=new Date();if(d.toDateString()==n.toDateString())return"";const m=new Date(+n+864e5);return d.toDateString()==m.toDateString()?"morgen ":d.toLocaleDateString("de-DE",{weekday:"short",day:"numeric",month:"numeric"})+" "}
function unwInfo(){const W=D.warn,now=Date.now(),st=sunTimes(HOME[0],HOME[1],now),el=sunElev(HOME[0],HOME[1],now);
  const sun=`<div class="ltr"><span>Sonne bei dir</span><b>${el>-.833?"☀️ Tag":el>-6?"🌅 Dämmerung":"🌙 Nacht"}</b><em>${st.up?`auf ${hm(st.up)} · unter ${hm(st.down)} Uhr`:"–"}</em></div>
    <div class="ltr"><span>Tageslänge</span><b>${st.up?f((st.down-st.up)/3600,1)+" h":"–"}</b><em>Sonnenhöhe jetzt ${f(el,0)}°</em></div>`;
  if(!W||W.error)return sun+`<p class="ltmuted">Warnungen des Wetterdienstes gerade nicht abrufbar.</p>`;
  const lab=x=>`<b style="color:${WCOL[x.level]}">${e(WNAME[x.level]||"")}</b>`,tt=x=>x.active?(x.end?`bis ${wd(x.end)}${hm(x.end)} Uhr`:"bis auf Weiteres"):`ab ${wd(x.start)}${hm(x.start)} Uhr`;
  const h=W.home||[],nst=Object.keys(W.states||{}).length;
  let s=`<div class="ltwx"><b style="color:${h.length?WCOL[h[0].level]:K.green}">${h.length?e(h[0].event):"Keine Warnung"}</b><span>${h.length?`${e(h[0].region||"")} · ${tt(h[0])}`:`für ${e(W.home_region)} (dein Landkreis), aktuell und in den nächsten 12 Stunden`}</span></div>`+sun;
  const it=(W.items||[]).slice(0,4);
  s+=it.length?it.map(x=>`<div class="ltr ltu"><span>${e(x.event)}</span>${lab(x)}<em>${x.regions} Kreis${x.regions>1?"e":""} · ${e(x.states.join(", "))} · ${tt(x)}</em></div>`).join("")
    :`<p class="ltmuted">Deutschlandweit gerade keine Warnung ab Stufe Gelb.</p>`;
  s+=`<p class="ltexp">Auf der Karte sind Bundesländer mit gültiger Warnung eingefärbt (Gelb, Orange, Rot, Violett), der Schatten zeigt, wo gerade Nacht oder Dämmerung ist (je dunkler, desto tiefer die Sonne). Starker Wind bringt viel Windstrom, bei Orkan schalten Anlagen zum Schutz ab; Schnee auf den Modulen nimmt Solarstrom weg.</p>
    <p class="ltfoot">Quelle: Deutscher Wetterdienst, amtliche Warnungen je Landkreis${W.stale?" (älterer Stand)":""}, ${nst} Bundesl${nst==1?"and":"änder"} betroffen. Sonnenstand berechnet.</p>`;
  return s}
/* Was wäre wenn … : Szenarien gebündelt in einer Bühne, je Kachel eine große Zahl und ein Satz */
function wwiScene(){const r=noFossil(),m=D.mix,n=m&&m.now,cap=D.cap&&D.cap.mw;if(!r||!n||!(r.load>0))return`<p class="ltmuted">Daten fehlen gerade.</p>`;
  const mw=n.mw,W=(mw.Wind||0)/1000,S=(mw.Solar||0)/1000,ee=W+S+((mw.Biomasse||0)+(mw.Wasser||0))/1000,ld=r.load,imp=r.imp;
  const own=Math.min(100,(W+S)/ld*100),bh=ee-W-S,kNow=(W+S)>.05?Math.max(0,ld-((mw.Biomasse||0)+(mw.Wasser||0))/1000)/(W+S):Infinity;
  const H=(m.hours||[]).filter(h=>h.mw);let nd=0,ws=0;H.forEach(h=>{const g=Object.values(h.mw).reduce((a,b)=>a+b,0);const lh=((D.live&&D.live.load_hours)||[]).find(x=>x[0]==h.t);nd+=Math.max(0,(lh?lh[1]:g)-(h.mw.Biomasse||0)-(h.mw.Wasser||0));ws+=(h.mw.Wind||0)+(h.mw.Solar||0)});
  const kDay=ws>0&&H.length>=20?nd/ws:null,L=D.lows&&D.lows.runs&&D.lows.runs[0],Y=D.stor&&D.stor.years,bat=Y&&Y.length?Y[Y.length-1].gwh||0:0,have=bat*.4+((D.pump&&D.pump.cap_gwh)||40)*.6,need=L?(L.fossil_gwh||0)+(L.nuclear_gwh||0):0;
  const x=k=>k==null?"–":k===Infinity?"∞":k>=100?f(k)+"×":f(k,1)+"×";
  const tile=(ic,h,big,col,txt)=>`<div class="ltww"><small>${ic} ${h}</small><b style="color:${col}">${big}</b><span>${txt}</span></div>`;
  return `<div class="ltwwg">
    ${tile("🏭","Ohne Kohle und Gas",r.gap<.05?"0 GW":"−"+f(r.gap,1)+" GW",r.gap<.05?K.green:K.red,r.gap<.05?"Gerade fehlte nichts.":`${f(r.pct,0)} % des Verbrauchs fehlten. Speicher: ${f(r.cover,0)} GW für ~${f(r.hours,1)} h.`)}
    ${tile("🌍","Ohne die Nachbarländer",imp>.05?"−"+f(imp,1)+" GW":imp<-.05?"+"+f(-imp,1)+" GW":"± 0",imp>.05?K.yellow:K.green,imp>.05?`kommen netto aus dem Ausland, ${f(imp/ld*100,0)} % des Verbrauchs.`:imp<-.05?`Export. Ohne Nachbarn müssten Anlagen gedrosselt werden.`:"Import und Export halten sich die Waage.")}
    ${tile("🇩🇪","Ganz allein, nur Wind und Sonne",f(own,0)+" %",own>=95?K.green:own>=60?K.yellow:K.red,`des Verbrauchs decken Wind und Sonne. Biomasse + Wasser ${f(bh,1)} GW, Rest ${f(Math.max(0,ld-ee),1)} GW: Kohle, Gas, Import, Sonstige.`)}
    ${tile("🌬️","Einfach mehr Wind und Solar?",x(kNow),kNow>3?K.red:kNow>1.2?K.yellow:K.green,`so viele Anlagen wie heute bräuchte es jetzt ohne Speicher${kDay?`, mit Tagesspeicher ${x(kDay)}`:""}.${S<.05&&kNow>10?" Nachts bei Windstille hilft auch das Zehnfache kaum.":""}`)}
    ${landTile(r,W,S,mw)}
    ${L&&need?tile("🔋",`Speicher für ${L.days} Tage Flaute`,x(need/have),K.red,`mindestens so viele Speicher wie heute (~${f(have)} GWh nutzbar) für ${f(need)} GWh ${L.nuclear_gwh?"fossil + Kern":"Kohle + Gas"} ab ${new Date(L.from+"T12:00").toLocaleDateString("de-DE")}.`):""}
    ${rgTile()}
    <button class="ltww ltwwgo" data-wwmap><small>🗺️ Auf der Karte</small><b style="color:#ff8a80">rot = ohne Strom</b><span>Bundesländer reihum ohne Strom, wenn Kohle und Gas jetzt fehlten ›</span></button>
  </div><p class="ltfoot">Gedankenexperimente mit Werten von jetzt, keine Prognose. Speicher ohne Import und Verluste, Heimspeicher anteilig. Platz: nur Wind an Land bei heutiger Windstärke, ohne Speicher und Solar-Zubau. Geplant sind zusätzlich Speicher, Leitungen und Gas-/Wasserstoff-Reserve.</p>`}
// Reicht der Platz? Lücke jetzt nur mit mehr Wind an Land schließen (bei der Auslastung, die Wind gerade hat)
function landTile(r,W,S,mw){const I=instGw(),R=D.rg;const won=I&&I.won!=null?I.won:R?R.cap_on_mw/1000:null,wall=I?(I.wind!=null?I.wind:I.won+I.woff):null,g2=(R&&R.wind_2pct_gw)||157;
  if(!won||!wall)return"";const miss=Math.max(0,r.load-((mw.Biomasse||0)+(mw.Wasser||0))/1000-W-S),cf=W/wall,cur=won/g2*2;
  const tile=(big,col,txt)=>`<div class="ltww"><small>🗺️ Reicht der Platz für Windräder?</small><b style="color:${col}">${big}</b><span>${txt}</span></div>`;
  if(miss<.05)return tile(f(cur,1)+" %",K.green,`der Landesfläche nutzt Wind an Land heute (~${f(won)} GW). Gerade reicht das ohne Zubau.`);
  if(cf<.01)return tile("unbegrenzt",K.red,`Fast Windstille (Wind liefert ${f(cf*100,1)} % seiner Leistung): auch beliebig viele Windräder brächten jetzt kaum mehr.`);
  const need=won+miss/cf,p=need/g2*2;
  return tile(f(p,p<10?1:0)+" %",p>2?K.red:p>cur*1.5?K.yellow:K.green,`der Landesfläche bräuchte Wind an Land (${f(need)} statt ${f(won)} GW), um allein ${f(miss,1)} GW aus Kohle, Gas, Import zu ersetzen. Heute ~${f(cur,1)} %, vorgesehen 2 %.`)}
const ZN={"50Hertz":["Osten","50Hertz"],"TenneT":["Nord + Bayern","TenneT"],"Amprion":["Westen","Amprion"],"TransnetBW":["Südwesten","TransnetBW"]};
function rgFill(c){return c<.10?"#6b1c1c":c<.30?"#5c4a14":"#14532d"}
function rgCol(c){return c<.10?K.red:c<.30?K.yellow:K.green}
function rgNow(){const R=D.rg;if(!R||!R.zones||!R.last)return null;const o={};for(const z in R.zones){const Z=R.zones[z],h=Z.hours.find(x=>x[0]==R.last)||[0,0,0];
  o[z]={on:h[1],off:h[2],cf:h[1]/Z.cap_on_mw,cap:Z.cap_on_mw,capo:Z.cap_off_mw}}return o}
function rgStand(){const R=D.rg;if(!R||!R.last)return"";const d=new Date(R.last*1000),old=Date.now()/1000-R.last>30*3600;
  return d.toLocaleDateString("de-DE",{day:"2-digit",month:"2-digit"})+" "+hm(R.last)+" Uhr"+(old||R.stale?" (älterer Stand)":"")}
function rgTile(){const o=rgNow();if(!o)return"";const zs=Object.keys(o),low=zs.filter(z=>o[z].cf<.10).length;
  return `<button class="ltww ltwwgo" data-wwrg><small>🌬️ Weht er woanders?</small><b style="color:${low==zs.length?K.red:low?K.yellow:K.green}">${low} von ${zs.length}</b><span>Netzgebiete mit schwachem Wind (unter 10 % der Leistung), Stand ${rgStand()} ›</span></button>`}
function rgSpark(Z){const v=Z.hours.map(h=>h[1]/Z.cap_on_mw);if(v.length<2)return"";const w=90,h=20,mx=Math.max(.4,...v),x=i=>i*w/(v.length-1),y=a=>h-1-a/mx*(h-2);
  return `<svg viewBox="0 0 ${w} ${h}" class="ltrgs" aria-hidden="true"><rect x="0" y="${y(.1).toFixed(1)}" width="${w}" height="${(h-1-y(.1)).toFixed(1)}" style="fill:#5a1f1f"/><polyline points="${v.map((a,i)=>`${x(i).toFixed(1)},${y(a).toFixed(1)}`).join(" ")}" style="fill:none;stroke:#9fd8ff;stroke-width:1.3"/></svg>`}
function rgOverlay(){const R=D.rg,o=rgNow();if(!o)return `<div class="ltov ltnf ltrgv"><b class="ltnfh">Wind je Netzgebiet</b><p>${R&&R.error?"Quelle (SMARD) gerade nicht erreichbar.":"Daten werden geladen."}</p></div>`;
  const zs=Object.keys(o),low=zs.filter(z=>o[z].cf<.10).length,hi=zs.filter(z=>o[z].cf>=.30).length;
  const verdict=low==zs.length?[K.red,"Überall schwacher Wind: mehr Windräder an anderer Stelle hätten jetzt kaum geholfen."]:low&&hi?[K.yellow,"Hier Wind, dort Flaute: Leitungen müssten den Strom verteilen."]:low?[K.yellow,"Teils schwach, nirgends kräftig: Ausgleich übers Land reicht nicht."]:hi==zs.length?[K.green,"Wind weht gerade überall gut."]:[K.yellow,"Mäßiger Wind in allen Gebieten."];
  const ofs=zs.filter(z=>o[z].off!=null),off=ofs.reduce((a,z)=>a+o[z].off,0),nz=zs.length,miss=(R.missing||[]).length;
  return `<div class="ltov ltnf ltrgv"><b class="ltnfh">Wind an Land · ${rgStand()}</b><p class="ltrgvd" style="color:${verdict[0]}">${verdict[1]}</p>
    ${zs.map(z=>`<div class="ltrg"><span>${ZN[z][0]}<small>${ZN[z][1]}</small></span>${rgSpark(R.zones[z])}<b style="color:${rgCol(o[z].cf)}">${f(o[z].cf*100)} %</b><em>${f(o[z].on/1000,1)} / ${f(o[z].cap/1000,0)} GW</em></div>`).join("")}
    <p>14 Tage: ${R.all_low_h?`in <b>${R.all_low_h} von ${R.hours_common} h</b> wehte es in ${nz==4?"allen vier":`allen ${nz}`} Gebieten zugleich schwach (unter 10 %)`:`nie wehte es in ${nz==4?"allen vier":`allen ${nz}`} Gebieten zugleich schwach (unter 10 %)`}, in ${R.any_high_h} h lief mindestens eines mit 30 % oder mehr. Auf See: ${ofs.length?`${f(off/1000,1)} von ${f(R.cap_off_mw/1000,1)} GW`:"–"}.${miss?` ${miss} Gebiet${miss>1?"e":""} gerade ohne Daten.`:""}</p>
    <p class="ltfoot ltrgq">Linie = Auslastung 14 Tage, rot = unter 10 %. SMARD (Bundesnetzagentur), Stundenwerte mit einigen Stunden Verzögerung. Leistung je Gebiet geschätzt: Bundesländer zugeordnet (MaStR Ende 2025), echte Gebietsgrenzen weichen ab.</p><p class="ltfoot ltrgqs">SMARD, Stundenwerte. Leistung je Gebiet geschätzt (Länder zugeordnet).</p></div>`}
function faktInfo(){const F=D.fakt&&D.fakt.items;if(!F)return`<p class="ltmuted">Liste lädt…</p>`;const late=F.filter(x=>x.overdue).length;
  const dd=s=>{const d=new Date(s+"T12:00:00");return isNaN(d)?s:d.toLocaleDateString("de-DE",{month:"2-digit",year:"numeric"})};
  const fv=x=>x.unit=="Datum"?new Date(x.value+"T12:00:00").toLocaleDateString("de-DE"):x.unit=="Jahr"?String(x.value):String(x.value).replace(".",",")+" "+e(x.unit);
  return `<div class="ltwx"><b style="color:${late?K.yellow:K.green}">${late?late+" zu prüfen":"Alle Werte aktuell"}</b><span>${F.length} feste Werte aus Gesetzen und Statistiken, die keine Schnittstelle liefert</span></div>`+
    F.filter(x=>typeof x.value=="number"||x.unit=="Datum").slice(0,7).map(x=>`<div class="ltr"><span>${x.overdue?"⚠️ ":""}${e(x.text)}</span><b>${fv(x)}</b><em>${dd(x.stand)}</em></div>`).join("")+
    `<p class="ltfoot">Einmal im Monat werden diese Werte automatisch mit den Quellen abgeglichen (BNetzA, Gesetze, UBA, Netzbetreiber). Live-Werte prüft ein Wächter auf plausible Bereiche.</p>`}
function infoHtml(k){const d=D.flows;if(["haus","akku","rek","wx"].indexOf(k)>=0)return houseInfo(k);if(k=="warum")return priceWhy();if(k=="neg")return negInfo();if(k=="teil")return partsInfo();if(k=="gas")return gasInfo();if(k=="stor")return storInfo();if(k=="eingr")return eingrInfo();if(k=="kost")return kostInfo();const X={fakt:faktInfo,unw:unwInfo,ausbau:ausbauInfo,einsp:einspInfo,eu:euInfo,fq:fqInfo,spread:spreadInfo,jump:jumpInfo,prog:progInfo,t24:t24Info,pump:pumpInfo,lng:lngInfo,dich:dichInfo,last:lastInfo};if(X[k])return X[k]();
  if(k=="imp"){const t=d&&d.total;if(!t||!t.imp)return`<p class="ltmuted">${dw()} noch kein Import.</p>`;const tot=t.imp;
    const bar=Object.entries(d.mix_imp||{}).filter(x=>x[1]>0).map(([c,v])=>`<i style="width:${100*v/tot}%;background:${cc(c)}"></i>`).join("");
    const row=(ic,l,v)=>`<div class="ltr"><span>${ic} ${l}</span><b>${gwA(v,d)}</b><em>${pct(v,tot)} %</em></div>`,la=d.fallback?null:loadAvgToday(),ia=hrsOf(d)?t.imp/hrsOf(d):0;
    return `<div class="ltbar">${bar}</div>${row("☢️","Kernkraft",t.nuclear)}${row("🏭","Kohle",t.coal)}${row("🔥","Gas",t.gas)}${row("🌬️","Wind + Solar",t.ws)}
      <div class="ltr ltsum"><span>Import gesamt</span><b>${gwA(t.imp,d)}</b><em>${la?f(100*ia/la)+" % des Verbrauchs":tons(t.co2_t)+" CO₂"}</em></div>
      <p class="ltfoot">Leistung im Schnitt seit Mitternacht (${f(hrsOf(d),0)} h mit Daten)${la?`, Verbrauch Ø ${f(la/1000,1)} GW`:""}. CO₂ des Imports: ${tons(t.co2_t)}. Gleichzeitig exportiert: ${gwA(t.exp,d)}, netto ${t.net>=0?"Import":"Export"} ${gwA(Math.abs(t.net),d)}. Herkunft gerechnet aus dem Strommix der Nachbarn, nicht gemessen.</p>`}
  if(k=="nb"){const fl=d&&d.now&&d.now.flows||{},ks=Object.keys(fl).filter(x=>NAME[x]).sort((a,b)=>fl[b]-fl[a]),mx=Math.max(500,...ks.map(x=>Math.abs(fl[x])));
    return `<div class="ltnb">${ks.map(x=>{const v=fl[x],w=50*Math.abs(v)/mx,r=d.countries.find(c=>c.cc==x);
      return `<div class="ltnbr"><span>${FLAG[x]} ${NAME[x]}</span><div class="ltnbt"><i style="${v>0?`left:50%;width:${w}%;background:${cc(topCat(r))}`:`right:50%;width:${w}%;background:${K.exp}`}"></i></div><b>${sgn(v)}${f(Math.abs(v)/1000,1)}</b></div>`}).join("")}
      <div class="ltnbx"><span>← Export</span><span>GW</span><span>Import →</span></div></div>`}
  if(k=="price"){const a=(D.price&&D.price.slots||[]).concat(D.priceTom&&D.priceTom.slots||[]).filter(x=>x.spot!=null);if(a.length<8)return`<p class="ltmuted">Noch keine Preise.</p>`;
    const [w,h]=chartWH(150),mn=Math.min(0,...a.map(x=>x.spot)),mx=Math.max(...a.map(x=>x.spot)),t0=a[0].t,t1=a[a.length-1].t+900,xx=t=>(t-t0)/(t1-t0)*w,yy=v=>h-22-(v-mn)/(mx-mn||1)*(h-40);
    const nw=Date.now()/1000,all=hourly(a),nxt=all.filter(x=>x.t+3600>nw),hrs=nxt.length>=3?nxt:all,b=cheapest(hrs,3),top=hrs.reduce((p,c)=>c.v>p.v?c:p);
    let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Börsenstrompreis heute und morgen">`;
    if(b)s+=`<rect x="${xx(b.t)}" y="0" width="${xx(b.t+3*3600)-xx(b.t)}" height="${h-22}" style="fill:${K.green};opacity:.16"/>`;
    s+=`<polyline points="${a.map(x=>`${xx(x.t).toFixed(1)},${yy(x.spot).toFixed(1)}`).join(" ")}" style="fill:none;stroke:${K.yellow};stroke-width:2"/>`;
    if(mn<0)s+=`<line x1="0" x2="${w}" y1="${yy(0)}" y2="${yy(0)}" style="stroke:${K.line}"/>`;
    if(nw>t0&&nw<t1)s+=`<line x1="${xx(nw)}" x2="${xx(nw)}" y1="0" y2="${h-22}" style="stroke:#fff;stroke-dasharray:3 3"/>`;
    s+=`<line x1="0" x2="${w}" y1="${yy(mn)}" y2="${yy(mn)}" style="stroke:${K.line}"/>`;
    const stp=w>=460?21600:43200;
    for(let t=Math.ceil(t0/3600)*3600;t<t1;t+=3600){const hr=hourOf(t),x=xx(t);
      if(hr==0){s+=`<line x1="${x}" x2="${x}" y1="0" y2="${h-22}" style="stroke:#3a4b5e"/>`;if(x>30&&x<w-30)s+=`<text x="${x}" y="${h-4}" class="lax lax2" text-anchor="middle">morgen</text>`}
      else if((hr*3600)%stp==0&&x>30&&x<w-30&&Math.abs(x-xx(t-hr*3600+86400))>50&&Math.abs(x-xx(t-hr*3600))>50)s+=`<text x="${x}" y="${h-4}" class="lax" text-anchor="middle">${hr} Uhr</text>`}
    s+=`<text x="2" y="14" class="lax">${f(mx,0)} ct</text></svg>`;
    return s+`<div class="ltr"><span>🟢 Günstigste 3 h</span><b>${wd(b.t)}${hm(b.t)}–${hm(b.t+3*3600)}</b><em>Ø ${f(b.v,1)} ct</em></div><div class="ltr"><span>🔴 Teuerste Stunde</span><b>${wd(top.t)}${hm(top.t)} Uhr</b><em>${f(top.v,1)} ct</em></div>`}
  if(k=="gen"){const m=D.mix;if(!m||!m.hours||m.hours.length<2)return`<p class="ltmuted">Noch keine Stundenwerte.</p>`;
    const [w,h]=chartWH(170),ld=(D.live&&D.live.load_hours)||[],mx=Math.max(...m.hours.map(x=>Object.values(x.mw).reduce((a,b)=>a+b,0)),...ld.map(x=>x[1]))*1.05,bw=w/24;
    const ord=["Wind","Solar","Biomasse","Wasser","Pumpspeicher","Gas","Steinkohle","Braunkohle","Sonstige"];let s=`<svg viewBox="0 0 ${w} ${h}" class="ltchart" role="img" aria-label="Erzeugung und Verbrauch je Stunde">`;
    for(const x of m.hours){let y=h-22;const x0=hourOf(x.t)*bw;for(const k of ord){const v=x.mw[k]||0;if(!v)continue;const hh=v/mx*(h-34);y-=hh;s+=`<rect x="${(x0+.6).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw-1.2).toFixed(1)}" height="${hh.toFixed(1)}" style="fill:${cc(k)}"/>`}}
    if(ld.length>1)s+=`<polyline points="${ld.map(x=>`${(hourOf(x[0])*bw+bw/2).toFixed(1)},${(h-22-x[1]/mx*(h-34)).toFixed(1)}`).join(" ")}" style="fill:none;stroke:#fff;stroke-width:2.2;stroke-dasharray:6 3"/>`;
    s+=[0,6,12,18].map(t=>`<text x="${t*bw+1}" y="${h-4}" class="lax">${t} Uhr</text>`).join("")+`<text x="${w}" y="14" class="lax" text-anchor="end">${f(mx/1000)} GW</text></svg>`;
    return s+`<div class="ltleg">${ord.filter(k=>m.hours.some(x=>x.mw[k]>0)).map(k=>`<span><i style="background:${cc(k)}"></i>${k}</span>`).join("")}${ld.length>1?`<span><i class="ltdash"></i>Verbrauch</span>`:""}</div>`}
  if(k=="src"){const n=D.mix&&D.mix.now,cap=D.cap&&D.cap.mw||{};if(!n)return"";const ks=Object.keys(n.mw).filter(x=>n.mw[x]>0&&cap[x]).sort((a,b)=>n.mw[b]/cap[b]-n.mw[a]/cap[a]);
    if(!ks.length)return`<p class="ltmuted">Installierte Leistung noch nicht geladen.</p>`;
    return ks.map(x=>{const u=Math.min(100,100*n.mw[x]/cap[x]);return `<div class="ltu"><span><i style="background:${cc(x)}"></i>${x}</span><div class="ltut"><i style="width:${u}%;background:${cc(x)}"></i></div><b>${f(u)} %</b><em>${gw(n.mw[x])} von ${f(cap[x]/1000)} GW</em></div>`}).join("")+
      `<p class="ltfoot">Wie viel der installierten Leistung gerade läuft${D.cap.year?` (Stand ${D.cap.year})`:""}.</p>`}
  if(k=="home"){const fw=typeof SUM!="undefined"&&SUM&&SUM.flow,n=D.mix&&D.mix.now;if(!fw)return`<p class="ltmuted">Keine Hausdaten.</p>`;
    const g=fw.grid||0,ws=n&&wsNow()/genNow()*100;
    return `<div class="lthome"><div><span>☀️ Deine Anlage</span><b>${kw(fw.pv)}</b></div><div><span>🏠 Dein Verbrauch</span><b>${kw(fw.load)}</b></div>
      <div><span>🔌 Netz</span><b>${kw(g)}</b><em>${g>15?"Bezug":g<-15?"Einspeisung":"ruhig"}</em></div><div><span>🔋 Akku</span><b>${f(fw.soc)} %</b></div></div>
      ${typeof SUM!="undefined"&&SUM.autarky_today!=null?`<div class="ltr"><span>Heute selbst versorgt</span><b>${f(SUM.autarky_today)} %</b><em>&nbsp;</em></div>`:""}
      ${ws!=null?`<div class="ltr"><span>Deutschland gerade aus Wind + Solar</span><b>${f(ws)} %</b><em>&nbsp;</em></div>`:""}`}
  if(k=="low"){const L=D.lows&&D.lows.runs&&D.lows.runs[0];if(!L)return`<p class="ltmuted">Dunkelflauten-Liste wird geladen.</p>`;
    const r2=D.lows.runs.slice(1,4);
    return `<div class="ltlow"><b>${L.days} Tage</b><span>${new Date(L.from+"T12:00").toLocaleDateString("de-DE")} bis ${new Date(L.to+"T12:00").toLocaleDateString("de-DE")}</span>
      <em>Wind + Solar lieferten im Schnitt nur ${f(L.avg,1)} % ihrer installierten Leistung</em></div>
      <div class="ltr"><span>🏭 Kohle und Gas liefen</span><b>Ø ${f(L.fossil_gwh/L.days/24,1)} GW</b><em>${tons(L.co2_sum_t)} CO₂</em></div>
      ${r2.map(x=>`<div class="ltr"><span>${new Date(x.from+"T12:00").toLocaleDateString("de-DE",{month:"short",year:"numeric"})}</span><b>${x.days} Tage</b><em>Ø ${f(x.avg,1)} %</em></div>`).join("")}`}
  return""}

/* ---------- Bühne + Infofeld wechseln ---------- */
function dots(n,i,attr){return `<button class="ltbtn ltnav" ${attr}="${(i-1+n)%n}" aria-label="Vorherige Ansicht">‹</button><span class="ltcnt">${i+1} / ${n}</span><button class="ltbtn ltnav" ${attr}="${(i+1)%n}" aria-label="Nächste Ansicht">›</button>`}
function restartBar(el,ms){if(!el)return;el.style.transition="none";el.style.width="0";void el.offsetWidth;const inf=el.id=="ltinp";
  if(inf?S.pausedI:S.paused){const k=inf?"inLeft":"stLeft";
    /* Neuaufbau der Seite während der Pause (neue Daten, Tab zurück): Balken bleibt an seiner Stelle, Restzeit bleibt */
    if(S.keep&&S[k]!=null){el.style.width=Math.max(0,Math.min(100,100*(1-S[k]/ms)))+"%";return}
    S[k]=ms;return}
  {el.style.transition=`width ${ms}ms linear`;el.style.width="100%"}}
/* ---------- Gedankenexperiment: jetzt ohne Kohle und Gas ----------
   Grobe Rechnung mit den aktuellen Werten: fehlende fossile Leistung gegen Pumpspeicher, Großbatterien und freie Leitungen
   ins Ausland. Was übrig bleibt, müsste abgeschaltet werden, reihum nach Bundesländern (Anteile am Stromverbrauch, gerundet). */
const NF={ntc:29,pump:6.5,shares:{NW:24,BY:15,BW:13,NI:10,HE:7,RP:5,SN:4,BB:3.2,ST:3,SH:2.5,BE:2.6,HH:2.4,TH:2.3,SL:1.6,MV:1.4,HB:1}};
const NF_ORDER=["NW","BY","BW","NI","HE","SN","RP","BB","ST","SH","BE","HH","TH","SL","MV","HB"];
function noFossil(){const n=D.mix&&D.mix.now;if(!n||!n.mw||!Object.keys(n.mw).length)return null;const mw=n.mw,gw=k=>(mw[k]||0)/1000;
  const fos=gw("Gas")+gw("Braunkohle")+gw("Steinkohle"),fl=(D.flows&&D.flows.now&&D.flows.now.flows)||{};let imp=0;for(const k in fl)imp+=fl[k]/1000;
  const gen=Object.values(mw).reduce((a,b)=>a+b,0)/1000,load=(D.live&&D.live.load?D.live.load/1000:gen+imp);
  // Exportiert Deutschland gerade, fiele zuerst der Export weg
  const gap=Math.max(0,fos+Math.min(0,imp));
  // Speicher: Pumpspeicher ~6,5 GW, Batterien nur anteilig (Heimspeicher versorgen nur ihr eigenes Haus)
  const by=D.stor&&D.stor.years||[],ly=by.length?by[by.length-1]:{},kB=.4,batGw=(ly.gw||0)*kB,batGwh=(ly.gwh||0)*kB,pumpGwh=((D.pump&&D.pump.cap_gwh)||40)*.6;
  const pFree=Math.max(0,NF.pump-gw("Pumpspeicher")),cap=pFree+batGw,cover=Math.min(gap,cap);   // laufende Pumpspeicher sind schon in der Erzeugung
  // Dauer: bis der erste Speicher bei anteiliger Last leer ist, danach reicht die Leistung nicht mehr
  const k0=cap>.05?cover/cap:0,hours=k0>0?Math.min(batGw>.05?batGwh/(batGw*k0):1e9,pFree>.05?pumpGwh/(gw("Pumpspeicher")+pFree*k0):1e9):0,now=gap-cover,head=Math.max(0,NF.ntc-Math.max(0,imp));
  // Ohne Speicher und ohne Zusatzimport: reihum abschalten, alle 15 min beginnt die Reihe bei einem anderen Land
  const shed=[];let sum=0;const st=Math.floor(Date.now()/9e5)%NF_ORDER.length,tot=Object.values(NF.shares).reduce((a,b)=>a+b,0);
  for(let i=0;i<NF_ORDER.length&&sum<gap-.05;i++){const k=NF_ORDER[(st+i)%NF_ORDER.length];shed.push(k);sum+=load*NF.shares[k]/tot}
  return{fos,gap,load,imp,cover,hours,now,head,shed,shedGw:sum,pct:load?Math.min(100,gap/load*100):0,shedPct:load?Math.min(100,sum/load*100):0,t:n.t}}
function noFosOverlay(){const r=noFossil();if(!r)return `<div class="ltov ltnf"><b class="ltnfh">Gedankenexperiment</b><p>Gerade keine Erzeugungsdaten, Rechnung nicht möglich.</p></div>`;
  if(r.gap<.05)return `<div class="ltov ltnf"><b class="ltnfh">Gedankenexperiment</b><p>Gerade liefern Kohle und Gas kaum etwas oder es wird mehr exportiert: ohne sie fehlte jetzt nichts.</p></div>`;
  return `<div class="ltov ltnf"><b class="ltnfh">Gedankenexperiment · ${hm(r.t)} Uhr</b><div class="ltr"><span>Es fehlten ohne Kohle und Gas</span><b style="color:${K.red}">${f(r.gap,1)} GW</b></div>
    <div class="ltr"><span>Anteil am Verbrauch</span><b>${f(r.pct,0)} %</b></div>
    <p>Speicher decken davon höchstens ${f(r.cover,1)} GW für etwa ${f(r.hours,1)} h${r.now>.05?`, ${f(r.now,1)} GW fehlen sofort`:""}. Ohne Speicher und Zusatzimport: rot = ${r.shed.length} Bundesl${r.shed.length==1?"and":"änder"} (${f(r.shedPct,0)} % des Verbrauchs) reihum ohne Strom, Wechsel alle 15 min.</p>
    <p>Grenzleitungen: noch ${f(r.head,0)} GW frei, aber nie alle gleichzeitig nutzbar. Ob die Nachbarn so viel übrig hätten, ist bei Flaute in ganz Europa fraglich.</p>
    <p class="ltfoot ltnfq">Kein offizielles Szenario: Kohleausstieg spätestens 2038, Kernkraft seit 15.04.2023 aus, Gaskraftwerke (später Wasserstoff) sollen als Reserve bleiben bzw. neu gebaut werden. Öl, Müll, Sonstige bleiben an, Heimspeicher nur anteilig. Grenzkapazität ~29 GW (Modo Energy 2025), Länderanteile grob.</p></div>`}
function overlay(sc){if(sc.home)return `<div class="ltov">${infoHtml("home")}</div>`;if(sc.nofos)return noFosOverlay();if(sc.rg)return rgOverlay();
  return""}
function showStage(i,anim,keep){S.stage=(i+STAGE.length)%STAGE.length;const sc=STAGE[S.stage],box=q("#ltstage");if(!box)return;
  q("#ltsth").textContent=sc.t;q("#ltstd").innerHTML=dots(STAGE.length,S.stage,"data-sd");
  q("#ltstd").querySelectorAll("[data-sd]").forEach(b=>b.onclick=()=>{showStage(+b.dataset.sd,true);armStage()});
  const body=q("#ltstb");body.classList.toggle("ltauto",!!sc.wwi);
  if(sc.sankey||sc.house||sc.day||sc.facts||sc.home3d||sc.wwi){body.innerHTML=`<div class="ltfade">${sceneHtml(sc)}</div>`;S.vb=null;const wb=body.querySelector("[data-wwmap]");if(wb)wb.onclick=()=>{showStage(STAGE.findIndex(x=>x.nofos),true);armStage()};const wr=body.querySelector("[data-wwrg]");if(wr)wr.onclick=()=>{showStage(STAGE.findIndex(x=>x.rg),true);armStage()};if(sc.home3d){if(window.fitPills)fitPills(body);clampPills(body)}}
  else{if(!body.querySelector(".ltmap")){body.innerHTML=`<div class="ltmw">${mapSvg()}</div><div id="ltovw"></div><div class="ltmleg"><span class="ltmst"></span> · + Import · Kreis = Hauptquelle<span class="ltmnt"> · dunkel = Nacht</span><span class="ltmwl"></span></div>`;setVB(vbFor(null));bindMap()}
    const nf=sc.nofos?noFossil():null,rgo=sc.rg?rgNow():null,rgz={};if(rgo)for(const z in D.rg.zones)D.rg.zones[z].states.forEach(k=>rgz[k]=z);document.querySelectorAll("#v-netz .lst").forEach(p=>{p.classList.toggle("lhl",!!(sc.hl&&sc.hl.indexOf(p.dataset.st)>=0));p.classList.toggle("lshed",!!(nf&&nf.shed.indexOf(p.dataset.st)>=0));p.style.fill=rgo&&rgz[p.dataset.st]?rgFill(rgo[rgz[p.dataset.st]].cf):""});const wl=q("#ltwarn");if(wl)wl.style.display=sc.nofos||sc.rg?"none":"";const nl=q("#ltnight");if(nl)nl.style.display=sc.rg?"none":"";const mn=q("#v-netz .ltmnt");if(mn)mn.style.display=sc.rg?"none":"";
    zoomTo(vbFor(sc.rg&&innerWidth<600?{}:sc),anim?1400:0);const ov=q("#ltovw");if(ov&&!S.sel)ov.innerHTML=overlay(sc);const ms=q("#v-netz .ltmst");if(ms)ms.textContent=(sc.rg?"Grenzflüsse ":"")+flowStand();mapLayers();if(sc.nofos){const l=q("#v-netz .ltmwl");if(l)l.textContent=" · rot = ohne Strom (Gedankenexperiment)"}if(sc.rg){const l=q("#v-netz .ltmwl");if(l)l.textContent=" · Land = Wind an Land im Netzgebiet: rot unter 10 %, gelb bis 30 %, grün darüber"}const lg=q("#v-netz .ltmleg");if(lg)lg.style.visibility="visible"}
  if(!keep)restartBar(q("#ltstp"),STAGE_MS)}
// Blasen im Hausbild: nie am Rand kleben, mindestens 14 Einheiten Abstand zum Bildrand
function clampPills(root){const svg=root&&root.querySelector(".lthome3d svg");if(!svg||!svg.viewBox||!svg.viewBox.baseVal)return;
  // Uhrzeit, Frequenz und Wetter zeigt die Energie-Seite schon anderswo: im Hausbild hier weglassen (Startseite unverändert)
  svg.querySelectorAll('.pill[data-go="frequenz"],.dial.wx').forEach(x=>x.remove());svg.querySelectorAll('.clk').forEach(t=>{const g=t.closest('.pill');if(g)g.remove()});const vb=svg.viewBox.baseVal,m=14;
  for(const g of svg.querySelectorAll(".pill")){let b;try{b=g.getBBox()}catch(err){continue}if(!b.width)continue;
    const dx=b.x+b.width>vb.x+vb.width-m?vb.x+vb.width-m-(b.x+b.width):b.x<vb.x+m?vb.x+m-b.x:0,dy=b.y+b.height>vb.y+vb.height-m?vb.y+vb.height-m-(b.y+b.height):b.y<vb.y+m?vb.y+m-b.y:0;
    if(dx||dy)g.setAttribute("transform",`translate(${dx.toFixed(1)} ${dy.toFixed(1)}) ${g.getAttribute("transform")||""}`)}}
// Das große Hausbild der Startseite (sceneSVG aus index.html), IDs umbenannt, damit es neben der Startseite nicht kollidiert
function homeScene(){try{if(typeof sceneSVG!="function"||!SUM||!SUM.flow)return`<p class="ltmuted">Hausbild lädt…</p>`;
  const h=sceneSVG(SUM.flow),ids=[...new Set([...h.matchAll(/\bid="([^"]+)"/g)].map(m=>m[1]))];let o=h;
  ids.forEach(i=>{o=o.split(`id="${i}"`).join(`id="lt-${i}"`).split(`url(#${i})`).join(`url(#lt-${i})`).split(`href="#${i}"`).join(`href="#lt-${i}"`)});
  return `<div class="lthome3d scene">${o}</div>`}catch(err){return`<p class="ltmuted">Hausbild gerade nicht verfügbar.</p>`}}
function sceneHtml(sc){return sc.wwi?wwiScene():sc.home3d?homeScene():sc.house?houseFlow():sc.day?dayChart():sc.facts?factsChart():sankey()}
function showInfo(i){S.info=(i+INFO.length)%INFO.length;const it=INFO[S.info];q("#ltinh").textContent=it[1];
  q("#ltind").innerHTML=dots(INFO.length,S.info,"data-id");q("#ltind").querySelectorAll("[data-id]").forEach(b=>b.onclick=()=>{showInfo(+b.dataset.id);armInfo()});
  const b=q("#ltinb");b.style.fontSize="";b.innerHTML=`<div class="ltfade">${infoHtml(it[0])}</div>`;fitInfo(b,it[0]);restartBar(q("#ltinp"),INFO_MS)}
/* Großer Schirm: Info-Kachel endet bündig mit der Bühne. Ist der Inhalt zu hoch, wird nur die Grafik flacher gezeichnet (nie gestaucht). */
let FIT_H=0;
function fitInfo(b,k){const st=q("#v-netz .ltstage");if(!st||innerWidth<1100)return;
  const nv=document.querySelector("body>nav"),room=Math.min(st.getBoundingClientRect().bottom,nv?nv.getBoundingClientRect().top-8:1e4)-b.getBoundingClientRect().top-16,
    hh=()=>b.firstElementChild.offsetHeight,svg=b.querySelector(".ltchart");
  if(svg){const over=hh()-room,cur=svg.viewBox.baseVal.height;
    if(Math.abs(over)>=6&&!(over<0&&cur>=300)){FIT_H=Math.max(70,Math.min(300,Math.round(cur-over)));if(Math.abs(FIT_H-cur)>4)b.innerHTML=`<div class="ltfade">${infoHtml(k)}</div>`;FIT_H=0}}
  /* reicht das nicht (kleiner Fernseher), Schrift dieser Ansicht stufenweise etwas kleiner */
  let fs=parseFloat(getComputedStyle(b).fontSize);const min=Math.max(12,fs*.88);while(hh()>room+2&&fs>min){fs-=.5;b.style.fontSize=fs+"px"}
  /* letzter Schritt auf kleinen Fernsehern: Fußnote kürzen statt Schrift unlesbar klein */
  if(hh()>room+2)b.querySelectorAll(".ltfoot").forEach(x=>{x.textContent=x.textContent.replace(/^.*?(Quelle:)/,"$1")});
  if(hh()>room+2)b.querySelectorAll(".ltleg").forEach(x=>{if(hh()>room+2)x.style.display="none"})}
// Wechsel per Zeitgeber mit bekanntem Ende: Pause merkt sich die Restzeit, Weiter läuft an derselben Stelle weiter (Nutzer 22.12.)
function armStage(ms){clearTimeout(S.stT);if(S.paused)return;ms=ms||STAGE_MS;S.stEnd=Date.now()+ms;
  S.stT=setTimeout(()=>{if(view=="netz"&&!document.hidden)showStage(S.stage+1,true);armStage()},ms)}
function armInfo(ms){clearTimeout(S.inT);if(S.pausedI)return;ms=ms||INFO_MS;S.inEnd=Date.now()+ms;
  S.inT=setTimeout(()=>{if(view=="netz"&&!document.hidden)showInfo(S.info+1);armInfo()},ms)}
function bindMap(){document.querySelectorAll("#v-netz .lnb").forEach(g=>g.onclick=()=>{const k=g.dataset.cc;S.sel=S.sel==k?null:k;
  document.querySelectorAll("#v-netz .lnbc").forEach(c=>c.classList.toggle("lsel",c.parentNode.parentNode.dataset.cc==S.sel));
  const ov=q("#ltovw");if(ov)ov.innerHTML=S.sel?countryCard(S.sel):overlay(STAGE[S.stage]);
  if(S.sel&&!S.paused){togglePause();S.autoP=true}else if(!S.sel&&S.autoP){S.autoP=false;if(S.paused)togglePause()}})}
function countryCard(k){const r=D.flows&&D.flows.countries.find(x=>x.cc==k),o=r&&r.own||{},v=D.flows.now&&D.flows.now.flows[k];if(!r)return"";
  return `<div class="ltov"><div class="ltovh"><b>${FLAG[k]} ${NAME[k]}</b><button class="ltbtn" data-ovx aria-label="Schließen">✕</button></div>
    <div class="ltr"><span>Jetzt</span><b>${v==null?"–":v>0?`liefert ${f(v/1000,1)} GW`:`bekommt ${f(-v/1000,1)} GW`}</b><em>&nbsp;</em></div>
    <div class="ltr"><span>${dw()} im Saldo</span><b>${r.net>=0?"Import "+gwA(r.net,D.flows):"Export "+gwA(-r.net,D.flows)}</b><em>&nbsp;</em></div>
    <div class="ltr"><span>Größte Quelle</span><b>${e(o.top||"–")}</b><em></em></div>
    <div class="ltr"><span>☢️ Kernkraft</span><b>${f(o.nuclear)} %</b><em></em></div><div class="ltr"><span>🏭 Kohle</span><b>${f(o.coal)} %</b><em></em></div>
    <div class="ltr"><span>🌬️ Wind + Solar</span><b>${f(o.ws)} %</b><em></em></div><div class="ltr"><span>CO₂ je kWh</span><b>${f(o.g_kwh)} g</b><em></em></div></div>`}
// Pause/Weiter je Block (Nutzer 22.12.): Bühne, Info-Kachel und Laufschrift halten unabhängig voneinander an
const pbtn=(attr,on,what)=>`<button class="ltbtn ltpz${on?" on":""}" ${attr} aria-label="${on?what+" fortsetzen":what+" anhalten"}" title="${on?"Weiter":"Anhalten"}">${on?"▶":"❚❚"}</button>`;
function freezeBar(sel){const el=q(sel);if(el){const w=getComputedStyle(el).width;el.style.transition="none";el.style.width=w}}
function resumeBar(sel,ms){const el=q(sel);if(!el)return;void el.offsetWidth;el.style.transition=`width ${ms}ms linear`;el.style.width="100%"}
function setBtn(sel,on,what){const b=q(sel);if(b){b.textContent=on?"▶":"❚❚";b.setAttribute("aria-label",on?what+" fortsetzen":what+" anhalten");b.title=on?"Weiter":"Anhalten";b.classList.toggle("on",on)}}
function togglePause(){S.paused=!S.paused;if(!S.paused)S.autoP=false;setBtn("[data-ltpause]",S.paused,"Wechsel");
  if(S.paused){clearTimeout(S.stT);S.stLeft=Math.max(0,(S.stEnd||0)-Date.now());freezeBar("#ltstp")}
  else{const l=S.stLeft>300?S.stLeft:300;S.stLeft=null;resumeBar("#ltstp",l);armStage(l)}}
function togglePauseI(){S.pausedI=!S.pausedI;setBtn("[data-ltpausei]",S.pausedI,"Wechsel der Infos");
  if(S.pausedI){clearTimeout(S.inT);S.inLeft=Math.max(0,(S.inEnd||0)-Date.now());freezeBar("#ltinp")}
  else{const l=S.inLeft>300?S.inLeft:300;S.inLeft=null;resumeBar("#ltinp",l);armInfo(l)}}
function togglePauseT(){S.pausedT=!S.pausedT;const tk=q("#ltticker");S.tkTxt=S.pausedT&&tk?tk.textContent:null;setBtn("[data-ltpauset]",S.pausedT,"Laufschrift")}

/* ---------- Auswertung je Zeitraum (unten) ---------- */
const PERS=[["today","Heute"],["yday","Gestern"],["d7","7 Tage"],["d30","30 Tage"]];
function range(p){const t=new Date(),y=new Date(t-864e5);
  if(p=="yday")return[isoD(y),isoD(y)];if(p=="d7")return[isoD(new Date(t-6*864e5)),isoD(t)];if(p=="d30")return[isoD(new Date(t-29*864e5)),isoD(t)];return[isoD(t),isoD(t)]}
async function loadPer(){const [a,b]=range(N.per),key=a+b;if(N.key==key&&N.data)return;
  N.data=N.per=="today"&&D.flows?D.flows:await api(`grid/flows?start=${a}&end=${b}`);N.key=key}
function perHtml(){const d=N.data;if(!d)return"";const t=d.total,none=!d.days_with_data;
  const rows=d.countries.filter(x=>x.imp||x.exp).sort((a,b)=>b.net-a.net);
  return `<div class="ltper"><div class="lth"><h3>Import und Export im Zeitraum</h3><div class="ltchips">${PERS.map(([k,l])=>`<button class="ltbtn${k==N.per?" on":""}" data-np="${k}">${l}</button>`).join("")}</div></div>
   ${none?`<p class="ltmuted">Für diesen Zeitraum sind noch keine Grenzflüsse gespeichert.</p>`:`
   <div class="ltpk"><div><small>Import</small><b>${gwA(t.imp,d)}</b></div><div><small>Export</small><b>${gwA(t.exp,d)}</b></div>
     <div><small>Saldo</small><b style="color:${t.net>0?"#c4b5fd":K.green}">${sgn(t.net)}${gwA(Math.abs(t.net),d).replace("Ø ","")}</b></div>
     <div><small>☢️ Kernkraft-Import</small><b>${gwA(t.nuclear,d)}</b></div><div><small>🏭 Kohle-Import</small><b>${gwA(t.coal,d)}</b></div><div><small>CO₂ des Imports</small><b>${tons(t.co2_t)}</b></div></div>
   <div class="lttw"><table class="lttab"><thead><tr><th>Land</th><th>Import Ø GW</th><th>Export Ø GW</th><th>Kern</th><th>Kohle</th><th>g CO₂/kWh</th></tr></thead><tbody>
   ${rows.map(x=>`<tr><td>${FLAG[x.cc]} ${NAME[x.cc]}</td><td>${x.imp?gwN(x.imp,d):"–"}</td><td>${x.exp?gwN(x.exp,d):"–"}</td><td>${x.imp?pct(x.nuclear,x.imp)+" %":"–"}</td><td>${x.imp?pct(x.coal,x.imp)+" %":"–"}</td><td>${f(x.own&&x.own.g_kwh)}</td></tr>`).join("")}
   </tbody></table></div><p class="ltfoot">Import/Export als Leistung im Schnitt in GW (Menge ÷ ${f(hrsOf(d),0)} h mit Daten). Kern/Kohle = Anteil am Strom, den wir aus dem Land bekommen haben.${d.days_with_data<d.days?` Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.`:""}</p>`}</div>`}
function bindPer(){document.querySelectorAll("#v-netz [data-np]").forEach(b=>b.onclick=async()=>{N.per=b.dataset.np;N.key=null;try{await loadPer()}catch(err){}
  const box=q("#ltperbox");if(box){box.innerHTML=perHtml();bindPer()}})}

/* ---------- Laden ---------- */
async function loadSlow(force){if(!force&&Date.now()-D.t<5*60e3&&D.flows)return false;D.t=Date.now();const tom=isoD(new Date(Date.now()+864e5)),old=JSON.stringify(D.flows&&D.flows.now);
  const tasks=[api("grid/flows").then(x=>D.flows=x),api("mix").then(x=>D.mix=x),api("prices").then(x=>D.price=x),api("prices?day="+tom).then(x=>D.priceTom=x).catch(()=>{}),api("grid/live").then(x=>D.live=x)],bg=[];
  if(Date.now()-D.capT>3600e3)bg.push(api("grid/capacity").then(x=>{D.cap=x;D.capT=Date.now()}));
  if(Date.now()-D.lowsT>6*3600e3)bg.push(api("mix/lows?max_share=10&mode=cf").then(x=>{(x.runs||[]).sort((a,b)=>b.days-a.days||a.avg-b.avg);D.lows=x;D.lowsT=Date.now()}).catch(()=>{}));
  if(Date.now()-D.hT>5*60e3){D.hT=Date.now();const d0=new Date();d0.setHours(0,0,0,0);
    bg.push(api(`series?keys=pv,load_power,battery_soc&start=${d0/1000}&end=${Date.now()/1000}&step=600`).then(x=>D.hs=x).catch(()=>{}),
      api("plan/today").then(x=>D.plan=x).catch(()=>{}),api("records").then(x=>D.rec=x).catch(()=>{}),api("weather").then(x=>D.wx=x).catch(()=>{}))}
  if(Date.now()-D.gT>3600e3){D.gT=Date.now();bg.push(api("grid/gas").then(x=>D.gas=x).catch(()=>{}),api("grid/storage").then(x=>D.stor=x).catch(()=>{}),api("grid/eingriffe").then(x=>D.eingr=x).catch(()=>{}))}
  if(Date.now()-D.xT>3600e3){D.xT=Date.now();const bad=x=>{if(!x||x.stale||x.error)D.xT=Date.now()-3000e3;return x};bg.push(api("grid/forecast").then(x=>D.fc=bad(x)).catch(()=>bad()),api("grid/lng").then(x=>D.lng=bad(x)).catch(()=>bad()))}
  if(Date.now()-(D.wT||0)>10*60e3){D.wT=Date.now();bg.push(api("grid/warn").then(x=>{if(x&&!x.error)D.warn=x;else D.wT=Date.now()-8*60e3}).catch(()=>{D.wT=Date.now()-8*60e3}))}
  bg.push(api("grid/freqstats").then(x=>D.fq=x).catch(()=>{}));if(Date.now()-(D.euT||0)>6*3600e3){const y=new Date(Date.now()-864e5),a=new Date(Date.now()-30*864e5);bg.push(api(`mix/eu?start=${isoD(a)}&end=${isoD(y)}`).then(x=>{D.eu=x;D.euT=Date.now()}).catch(()=>{}))}
  bg.push(api("grid/hourjump").then(x=>{D.jump=x;jumpLine()}).catch(()=>{}),api("grid/events").then(x=>D.ev=x).catch(()=>{}),api("grid/pump").then(x=>D.pump=x).catch(()=>{}));
  if(Date.now()-(D.rgT||0)>30*60e3){D.rgT=Date.now();bg.push(api("grid/regions").then(x=>{if(x&&x.zones)D.rg=x;else{D.rgT=Date.now()-25*60e3;if(!D.rg||!D.rg.zones)D.rg={error:1}}}).catch(()=>{D.rgT=Date.now()-25*60e3;if(!D.rg||!D.rg.zones)D.rg={error:1}}))}
  if(Date.now()-(D.faT||0)>6*3600e3)bg.push(api("fakten").then(x=>{D.fakt=x;D.faT=Date.now()}).catch(()=>{}));
  if(Date.now()-D.fT>3600e3)bg.push(api("grid/facts").then(x=>{D.facts=x;D.fT=Date.now()}).catch(()=>{}));
  // Seite erscheint, sobald die Kerndaten da sind; alles andere läuft im Hintergrund nach und erscheint beim nächsten Wechsel
  D.bg=Promise.allSettled(bg).then(()=>{if(view!="netz")return;try{mapLayers();const b=q("#ltinb"),it=INFO[S.info];if(b&&it){b.style.fontSize="";b.innerHTML=`<div>${infoHtml(it[0])}</div>`;fitInfo(b,it[0])}
    const sc=STAGE[S.stage],sb=q("#ltstb");if(sb&&sc&&(sc.house||sc.day||sc.facts))sb.innerHTML=`<div>${sceneHtml(sc)}</div>`;if(sc&&sc.rg&&!S.sel)showStage(S.stage,false,true)}catch(err){}});
  await Promise.allSettled(tasks);return old!=JSON.stringify(D.flows&&D.flows.now)}
async function loadLive(){try{D.live=await api("grid/live");updFreq()}catch(err){}sineStart();
  const sc=STAGE[S.stage],b=q("#ltstb");if(sc&&sc.house&&b)b.innerHTML=`<div>${houseFlow()}</div>`;if(sc&&sc.home3d&&b){const k=JSON.stringify(SUM&&SUM.flow);if(k!=S.h3k&&Date.now()-(S.h3t||0)>30e3){S.h3k=k;S.h3t=Date.now();b.innerHTML=`<div>${homeScene()}</div>`;if(window.fitPills)fitPills(b);clampPills(b)}}}

window.netzNF=()=>noFossil();
window.netzGo=(st,inf)=>{if(st!=null){showStage(st,true);armStage()}if(inf!=null){showInfo(inf);armInfo()}};
window.renderNetz=async function(){const v=q("#v-netz");if(!v)return;document.documentElement.classList.add("lt-on");
  if(!D.flows)v.innerHTML=`<div class="lt"><p class="ltmuted" style="padding:30px">Lade Stromnetz-Daten…</p></div>`;
  const changed=await loadSlow();if(!D.flows){v.innerHTML=`<div class="lt"><p class="ltmuted" style="padding:30px">Stromnetz-Daten gerade nicht erreichbar.</p></div>`;return}
  try{await loadPer()}catch(err){}
  if(view!="netz")return;
  v.innerHTML=`<div class="lt">${topBar()}<div class="ltmain">
    <div class="ltp ltstage" id="ltstage"><div class="lth"><h3 id="ltsth"></h3><div class="ltdots" id="ltstd"></div>${pbtn("data-ltpause",S.paused,"Wechsel")}</div>
      <div class="ltstb" id="ltstb"></div><div class="ltprog"><i id="ltstp"></i></div></div>
    <div class="ltright">${kpis()}${todayStrip()}${genBar()}<div class="ltrow2">${freqPanel()}
      <div class="ltp ltinfo"><div class="lth"><h3 id="ltinh"></h3><div class="ltdots" id="ltind"></div>${pbtn("data-ltpausei",S.pausedI,"Wechsel der Infos")}</div><div class="ltinb" id="ltinb"></div><div class="ltprog"><i id="ltinp"></i></div></div></div></div></div>
    <div class="ltp" id="ltperbox">${perHtml()}</div>
    <button class="ltp ltlink" data-nmix>🌍 Strommix je Stunde und alle Dunkelflauten seit 2015 <span>›</span></button>
    <p class="ltsrc">Daten: Fraunhofer ISE Energy-Charts (mit ENTSO-E), SMARD (Bundesnetzagentur), Netzfrequenz vom eigenen Wechselrichter. Karten: diva-gis / map-of-europe, vereinfacht.</p></div>`;
  S.keep=true;try{showStage(S.stage,false);showInfo(S.info)}finally{S.keep=false}armStage();armInfo();updFreq();sineStart();bindPer();
  v.querySelector("[data-ltpause]").onclick=togglePause;v.querySelector("[data-ltpausei]").onclick=togglePauseI;
  const tb=v.querySelector("[data-ltpauset]");if(tb)tb.onclick=togglePauseT;
  v.querySelector("[data-nmix]").onclick=()=>{document.documentElement.classList.remove("lt-on");openPage("mix")};
  const hb=v.querySelector("[data-nhum]");if(hb)hb.onclick=()=>humToggle(hb,true);
  v.addEventListener("click",ev=>{if(ev.target.closest("[data-ovx]")){S.sel=null;document.querySelectorAll("#v-netz .lnbc").forEach(c=>c.classList.remove("lsel"));const ov=q("#ltovw");if(ov)ov.innerHTML=overlay(STAGE[S.stage]);if(S.autoP){S.autoP=false;if(S.paused)togglePause()}}});
  if(changed)chime()};

// Uhr, Laufschrift, Live-Frequenz, Datenstand
let tick=0;
setInterval(()=>{if(view!="netz"||document.hidden)return;tick++;const c=q("#ltclock");if(c)c.textContent=new Date().toLocaleTimeString("de-DE",{hour:"2-digit",minute:"2-digit"});
  if(tick%2==0&&!S.pausedT){const t=ticker(),el=q("#ltticker");if(el&&t.length){el.classList.remove("in");void el.offsetWidth;el.textContent=t[(tick/2)%t.length];el.classList.add("in")}}},5000);
setInterval(()=>{if(view=="netz"&&!document.hidden)loadLive()},5000);
setInterval(async()=>{if(view=="netz"&&!document.hidden&&await loadSlow())renderNetz()},60e3);
let rsT=0;window.addEventListener("resize",()=>{clearTimeout(rsT);rsT=setTimeout(()=>{if(view!="netz"||!q("#ltstb"))return;const sc=STAGE[S.stage];
  if(sc.sankey||sc.house||sc.day||sc.facts)q("#ltstb").innerHTML=`<div class="ltfade">${sceneHtml(sc)}</div>`;else setVB(vbFor(sc));q("#ltinb").innerHTML=infoHtml(INFO[S.info][0])},300)});
document.addEventListener("kp:render",ev=>{if(ev.detail.view!="netz"){document.documentElement.classList.remove("lt-on");clearTimeout(S.stT);clearTimeout(S.inT);if(HUM.on)humToggle(null)}});

/* ---------- Netzbrummen und Gong (Web Audio) ----------
   Brummen: Grundton 100 Hz (wie ein Trafo), weich gefiltert, zwei leicht verstimmte Stimmen; ±50 mHz = ±2 Halbtöne.
   Gong: leiser, warmer Zweiklang, wenn neue Netzdaten kommen (nur solange der Ton an ist). */
const HUM={ctx:null,on:false,hz:null};
const humPref=()=>localStorage.getItem("kpHum")!=="0";
const humPitch=hz=>100*Math.pow(2,Math.max(-6,Math.min(6,(hz-50)*1000/50*2))/12);
function humStart(){const C=window.AudioContext||window.webkitAudioContext;if(!C)return false;
  const ctx=HUM.ctx=new C(),t=ctx.currentTime,out=ctx.createGain();out.gain.setValueAtTime(0,t);out.gain.linearRampToValueAtTime(.09,t+2.5);
  const lp=ctx.createBiquadFilter();lp.type="lowpass";lp.frequency.value=520;lp.Q.value=.7;lp.connect(out);out.connect(ctx.destination);
  const lfo=ctx.createOscillator(),lfoG=ctx.createGain();lfo.frequency.value=.12;lfoG.gain.value=.25;
  const breath=ctx.createGain();breath.gain.value=.75;lfo.connect(lfoG);lfoG.connect(breath.gain);breath.connect(lp);lfo.start();
  HUM.osc=[];for(const [mul,det,vol,type] of [[1,0,.55,"sine"],[1,-4,.45,"sine"],[2,3,.22,"triangle"],[3,0,.08,"sine"]]){
    const o=ctx.createOscillator(),g=ctx.createGain();o.type=type;o.detune.value=det;g.gain.value=vol;o.connect(g);g.connect(breath);
    o.frequency.value=humPitch(HUM.hz||50)*mul;o.start();HUM.osc.push([o,mul])}
  HUM.out=out;return true}
function humSet(hz){HUM.hz=hz;if(!HUM.ctx)return;const t=HUM.ctx.currentTime;for(const [o,mul] of HUM.osc)o.frequency.setTargetAtTime(humPitch(hz)*mul,t,.8)}
function humStop(){if(!HUM.ctx)return;const ctx=HUM.ctx,t=ctx.currentTime;HUM.out.gain.cancelScheduledValues(t);HUM.out.gain.setValueAtTime(HUM.out.gain.value,t);
  HUM.out.gain.linearRampToValueAtTime(0,t+1.2);setTimeout(()=>ctx.close(),1400);HUM.ctx=null}
function chime(){const ctx=HUM.ctx;if(!ctx)return;const t=ctx.currentTime+.05;
  for(const [fr,d,v] of [[659.25,0,.05],[987.77,.16,.04],[1318.5,.16,.012]]){const o=ctx.createOscillator(),g=ctx.createGain();o.type="sine";o.frequency.value=fr;
    g.gain.setValueAtTime(0,t+d);g.gain.linearRampToValueAtTime(v,t+d+.02);g.gain.exponentialRampToValueAtTime(.0001,t+d+2.2);o.connect(g);g.connect(ctx.destination);o.start(t+d);o.stop(t+d+2.4)}}
function humToggle(btn,user){HUM.on=!HUM.on;if(user)localStorage.setItem("kpHum",HUM.on?"1":"0");
  if(HUM.on){if(!humStart()){HUM.on=false;return}const p=D.live&&D.live.freq;if(p&&p.length)humSet(p[p.length-1][1])}else humStop();
  const b=btn||q("[data-nhum]");if(b){b.textContent=HUM.on?"🔊 Brummen an":"🔈 Brummen aus";b.setAttribute("aria-pressed",HUM.on)}}
document.addEventListener("visibilitychange",()=>{if(document.hidden&&HUM.on)humToggle(null)});
// Ton erst nach einem Tippen erlaubt: Tippen auf "Netz" (oder irgendwo, wenn die Seite direkt mit #netz offen ist) startet ihn
document.addEventListener("click",ev=>{if(HUM.on||!humPref()||ev.target.closest("[data-nhum]"))return;
  if(view=="netz"||ev.target.closest('nav button[data-v="netz"]'))humToggle(null)},true);

// Zeitraum-Zahlen für die Dunkelflauten-Liste (index.html, lowsDetail)
window.netzImportHtml=async function(from,to){
  const d=await api(`grid/flows?start=${from}&end=${to}`),t=d.total;
  if(!d.days_with_data)return `<p class="muted">Für diesen Zeitraum sind noch keine Grenzflüsse geladen.</p>`;
  const top=d.countries.filter(x=>x.net>0).slice(0,4).map(x=>`${FLAG[x.cc]||""} ${e(x.name)} ${gwA(x.net,d)}`).join(", ");
  return `<div class="row2"><span>Importiert / exportiert</span><b>${gwA(t.imp,d)} / ${gwA(t.exp,d)}</b></div>
    <div class="row2"><span><b>Saldo</b></span><b style="color:${t.net>0?"var(--red)":"var(--green)"}">${t.net>0?"Netto-Import ":"Netto-Export "}${gwA(Math.abs(t.net),d)}</b></div>
    <div class="row2"><span>☢️ davon Kernkraft aus dem Ausland</span><b>${gwA(t.nuclear,d)} · ${pct(t.nuclear,t.imp)} %</b></div>
    <div class="row2"><span>🏭 davon Kohlestrom aus dem Ausland</span><b>${gwA(t.coal,d)} · ${pct(t.coal,t.imp)} %</b></div>
    ${top?`<p class="small">Größte Netto-Lieferanten: ${top}.</p>`:""}${d.days_with_data<d.days?`<p class="small">Nur ${d.days_with_data} von ${d.days} Tagen mit Daten.</p>`:""}`};
// Start direkt auf #netz mit Daten aus dem Browser-Speicher: index.html war schneller als dieses Modul
if(typeof view!="undefined"&&view=="netz"&&typeof SUM!="undefined"&&SUM)renderNetz();
})();
