"use strict";
/* Tagesbericht: „Volt“ erklärt den letzten abgeschlossenen Tag der Energiewende (Nutzerwunsch 25.12.2026).
   Text, Zahlen, Ton (mp3) und Mundbewegung kommen fertig von /api/bericht (web/bericht.py). Hier: Figur, Grafiken, Abspielen.
   Kein Video: Alles wird live gezeichnet, im Takt des Tons. Ohne Ton läuft der Bericht stumm mit Untertiteln.
   TV-tauglich: kein color-mix(), keine var() in SVG-Attributen. */
(function(){
const q=s=>document.querySelector(s);
const f=(v,d=0)=>v==null||isNaN(v)?"–":(+v).toLocaleString("de-DE",{maximumFractionDigits:d,minimumFractionDigits:d});
const e=s=>String(s==null?"":s).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const n1=v=>v==null?"–":f(v,Math.abs(v)>=9.95?0:1);
const TZ="Europe/Berlin";
const HF=new Intl.DateTimeFormat("en-GB",{hour:"2-digit",hourCycle:"h23",timeZone:TZ});
const std=t=>parseInt(HF.format(new Date(t*1000)),10)%24;
const datum=(iso,o)=>new Date(iso+"T12:00:00Z").toLocaleDateString("de-DE",Object.assign({timeZone:"UTC"},o));
const K={t:"#e9eef4",d:"#9aa8b8",l:"#2a3b4e",acc:"#46c6ef",good:"#3ecf8e",mid:"#f6c344",bad:"#ff6159"};
const STUFE=[K.bad,"#ff9a5c",K.mid,"#9bd67a",K.good];
const MIX=["#76849a","#e8743b","#46c6ef","#1f8a57","#f6c344","#c9d3dd"];             // Kohle, Gas, Wind, Biomasse/Wasser, Sonne, Übrige (mix.namen)
const KAL=["#e8743b","#9a5f45","#4a5666","#3b83a1","#46c6ef"];             // schlecht … gut, auch bei Farbschwäche unterscheidbar

/* wie lange her? Der Ton nennt nur das Datum, „gestern“ steht auf dem Schirm und stimmt immer */
function vorTagen(iso,jetzt){const h=new Intl.DateTimeFormat("en-CA",{timeZone:TZ}).format(jetzt||new Date());
  const n=Math.round((Date.parse(h)-Date.parse(iso))/864e5);return n==1?"gestern":n==2?"vorgestern":n>2?"vor "+n+" Tagen":"heute"}

/* ---------- Figur ---------- */
function figur(p){
  return `<svg viewBox="0 10 400 500" role="img" aria-label="Volt, der Moderator">
  <defs>
    <linearGradient id="${p}h" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset=".55" stop-color="#d5e0ea"/><stop offset="1" stop-color="#93a6b8"/></linearGradient>
    <linearGradient id="${p}b" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2d5f86"/><stop offset="1" stop-color="#15344e"/></linearGradient>
    <linearGradient id="${p}a" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2a5a80"/><stop offset="1" stop-color="#1b4363"/></linearGradient>
    <linearGradient id="${p}v" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#16293a"/><stop offset="1" stop-color="#060c12"/></linearGradient>
    <linearGradient id="${p}d" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#24405a"/><stop offset="1" stop-color="#0c1824"/></linearGradient>
    <radialGradient id="${p}g"><stop offset="0" stop-color="#46c6ef" stop-opacity=".5"/><stop offset="1" stop-color="#46c6ef" stop-opacity="0"/></radialGradient>
    <radialGradient id="${p}y"><stop offset="0" stop-color="#ffe9a8" stop-opacity=".9"/><stop offset="1" stop-color="#f6c344" stop-opacity="0"/></radialGradient>
  </defs>
  <g data-r="korper">
    ${arm(p,"L",118)}
    <path d="M200 262 C150 262 116 274 108 304 L92 520 H308 L292 304 C284 274 250 262 200 262Z" fill="url(#${p}b)"/>
    <path d="M200 262 L160 268 L186 350 L200 330 L214 350 L240 268Z" fill="#f3f7fb"/>
    <path d="M160 268 L142 276 L178 392 L200 346Z" fill="#1c4160"/><path d="M240 268 L258 276 L222 392 L200 346Z" fill="#1c4160"/>
    <path d="M200 286 L174 273 V301Z" fill="#f39a2b"/><path d="M200 286 L226 273 V301Z" fill="#f39a2b"/><circle cx="200" cy="287" r="7" fill="#ffb95a"/>
    <path d="M262 338 l-10 17 h8 l-4 15 13 -20 h-8 l4 -12z" fill="#ffd54a"/>
    <rect x="180" y="232" width="40" height="36" rx="10" fill="#7d90a2"/><path d="M180 244h40M180 254h40" stroke="#5e7183" stroke-width="3"/>
    ${arm(p,"R",282)}
  </g>
  <g data-r="kopf">
    <path d="M200 92 V58" stroke="#93a6b8" stroke-width="6" stroke-linecap="round"/>
    <circle cx="200" cy="48" r="28" fill="url(#${p}y)" data-r="licht" opacity=".35"/><circle cx="200" cy="48" r="11" fill="#ffd54a"/>
    <rect x="92" y="138" width="26" height="54" rx="12" fill="#f39a2b"/><rect x="282" y="138" width="26" height="54" rx="12" fill="#f39a2b"/>
    <rect x="106" y="88" width="188" height="152" rx="62" fill="url(#${p}h)"/>
    <path d="M140 103 Q200 88 260 103" stroke="#fff" stroke-width="7" stroke-linecap="round" fill="none" opacity=".8"/>
    <rect x="124" y="112" width="152" height="108" rx="46" fill="url(#${p}v)" stroke="#7f93a6" stroke-width="3"/>
    <path d="M142 134 Q152 121 178 119" stroke="#fff" stroke-width="5" stroke-linecap="round" fill="none" opacity=".22"/>
    <g data-r="blick">
      <circle cx="168" cy="155" r="34" fill="url(#${p}g)"/><circle cx="232" cy="155" r="34" fill="url(#${p}g)"/>
      <g data-r="augL" transform="translate(168 155)"><rect x="-12" y="-16" width="24" height="32" rx="12" fill="#7fe3ff"/><circle cx="4" cy="-7" r="4.5" fill="#fff"/></g>
      <g data-r="augR" transform="translate(232 155)"><rect x="-12" y="-16" width="24" height="32" rx="12" fill="#7fe3ff"/><circle cx="4" cy="-7" r="4.5" fill="#fff"/></g>
      <path data-r="braL" d="M154 131 Q168 125 182 131" stroke="#7fe3ff" stroke-width="5" stroke-linecap="round" fill="none"/>
      <path data-r="braR" d="M218 131 Q232 125 246 131" stroke="#7fe3ff" stroke-width="5" stroke-linecap="round" fill="none"/>
    </g>
    <path data-r="mund" d="${mundPfad(0,.6,.8)}" fill="#0f5f7c" stroke="#7fe3ff" stroke-width="4.5" stroke-linejoin="round"/>
  </g>
  <path d="M20 432 H380 L400 520 H0Z" fill="url(#${p}d)"/><path d="M20 432 H380" stroke="#46c6ef" stroke-width="3"/>
    <text x="200" y="482" text-anchor="middle" font-size="25" font-weight="800" letter-spacing="5" fill="#e9eef4">VOLT</text>
  </svg>`}
// Arm aus zwei Gliedern: Schulter und Ellbogen drehen sich einzeln (Pose in takt())
function arm(p,s,x){const c=`url(#${p}a)`;
  return `<g data-r="arm${s}" transform="translate(${x} 300)"><path d="M0 0 V70" stroke="#1d486a" stroke-width="34" stroke-linecap="round"/>
    <g data-r="unter${s}" transform="translate(0 70)"><path d="M0 0 V52" stroke="#25547a" stroke-width="29" stroke-linecap="round"/><path d="M-13 58 H13" stroke="#f3f7fb" stroke-width="9" stroke-linecap="round"/>
      <path d="M-9 70 V88 M0 72 V93 M9 70 V88" stroke="#c4d1dd" stroke-width="8" stroke-linecap="round"/><path d="${s=="R"?"M-10 68 L-20 78":"M10 68 L20 78"}" stroke="#c4d1dd" stroke-width="8" stroke-linecap="round"/><circle cx="0" cy="70" r="14" fill="#dbe5ee"/></g></g>`}
// offen, breit 0..1; laune -1..1 zieht die Mundwinkel hoch oder runter
function mundPfad(o,b,l){const w=13+15*b,h=1.5+20*o*(1.15-.35*b),y=191,m=7*l*(1-.45*o);
  const p=v=>v.toFixed(1);return `M${p(200-w)} ${p(y-m)} Q200 ${p(y+m-h*.55)} ${p(200+w)} ${p(y-m)} Q200 ${p(y+m+h*1.5+1)} ${p(200-w)} ${p(y-m)}Z`}

/* ---------- Grafiken auf dem Schirm (Breite 640, st = erscheint mit Satz s der Szene) ---------- */
const st=(s,x)=>`<g class="st" data-s="${s}">${x}</g>`;
let FS=1;   // kleine Schrift auf dem Handy größer (die Grafik ist dort nur halb so breit)
const tx=(x,y,t,o={})=>`<text x="${x}" y="${y}"${o.r?` paint-order="stroke" stroke="#0e151d" stroke-width="6" stroke-linejoin="round"`:""} font-size="${(o.s||17)<20?(o.s||17)*FS:o.s}" font-weight="${o.w||500}" fill="${o.c||K.d}" text-anchor="${o.a||"start"}">${t}</text>`;
const svg=(h,x,l)=>`<svg viewBox="0 0 640 ${h}" role="img" aria-label="${e(l)}">${x}</svg>`;
const pol=(cx,cy,r,a)=>[(cx+r*Math.cos(a)).toFixed(1),(cy-r*Math.sin(a)).toFixed(1)];

function gStart(z){const u=z.daten.urteil;if(!u)return svg(360,tx(320,180,"Noch kein Vergleich mit dem Jahr möglich",{a:"middle",s:22,c:K.t}),"Kein Urteil");
  const cx=320,cy=262,R=200,r=138;let s="";
  for(let i=0;i<5;i++){const a=Math.PI*(1-i/5)-.012,b=Math.PI*(1-(i+1)/5)+.012,[x1,y1]=pol(cx,cy,R,a),[x2,y2]=pol(cx,cy,R,b),[x3,y3]=pol(cx,cy,r,b),[x4,y4]=pol(cx,cy,r,a);
    const p=o=>`<path d="M${x1} ${y1}A${R} ${R} 0 0 1 ${x2} ${y2}L${x3} ${y3}A${r} ${r} 0 0 0 ${x4} ${y4}Z" fill="${STUFE[i]}" opacity="${o}"/>`;
    s+=p(.28)+(i==u.stufe?st(1,p(1)):"")}                 // leuchtet erst, wenn Volt das Urteil sagt
  const ant=1-(u.platz-.5)/u.von,g=180*ant;
  s+=st(1,`<g transform="rotate(${(g).toFixed(1)} ${cx} ${cy})"><path d="M${cx-172} ${cy} L${cx} ${cy-8} V${cy+8}Z" fill="${K.t}"/></g><circle cx="${cx}" cy="${cy}" r="15" fill="${K.t}"/>`);
  s+=tx(cx-R,cy+30,"schlecht",{s:18})+tx(cx+R,cy+30,"gut",{s:18,a:"end"});
  s+=st(1,tx(cx,cy+66,e(u.wort[0].toUpperCase()+u.wort.slice(1))+"er Tag",{a:"middle",s:34,w:800,c:K.t}))+st(2,tx(cx,cy+97,`Platz ${u.platz} von ${u.von} Tagen`,{a:"middle",s:21}));
  return svg(368,s,"Urteil: "+u.wort)}

// Alle Tage des Jahres vom schwächsten zum stärksten, der Berichtstag ist markiert
function verteilung(d,col,y0,h,wenig="schwächster Tag",viel="stärkster Tag"){const v=d.reihe.filter(x=>x!=null),wert=v[v.length-1],s=[...v].sort((a,b)=>a-b),n=s.length,mx=Math.max(...s,1)*1.04;
  const X=i=>20+600*i/(n-1),Y=x=>y0+h-h*x/mx,i=s.indexOf(wert);
  let o=`<path d="M20 ${y0+h} ${s.map((x,j)=>"L"+X(j).toFixed(1)+" "+Y(x).toFixed(1)).join(" ")} L620 ${y0+h}Z" fill="${col}" opacity=".32"/>
    <path d="M${s.map((x,j)=>X(j).toFixed(1)+" "+Y(x).toFixed(1)).join(" L")}" fill="none" stroke="${col}" stroke-width="2.5"/><path d="M20 ${y0+h}H620" stroke="${K.l}" stroke-width="2"/>`;
  o+=tx(20,y0+h+24,wenig,{s:16})+tx(620,y0+h+24,viel,{s:16,a:"end"});
  const x=X(i),re=x>470;
  o+=st(0,`<path d="M${x.toFixed(1)} ${y0+h}V${(Y(wert)-26).toFixed(1)}" stroke="${K.t}" stroke-width="3"/><circle cx="${x.toFixed(1)}" cy="${Y(wert).toFixed(1)}" r="8" fill="${K.t}" stroke="#0e151d" stroke-width="3"/>`+
    tx(x+(re?-12:12),Math.max(y0-2,Y(wert)-22),"dieser Tag",{s:18,w:750,c:K.t,r:1,a:re?"end":"start"}));
  if(d.mittel!=null){const ym=Y(d.mittel);o+=st(0,`<path d="M20 ${ym.toFixed(1)}H620" stroke="${K.t}" stroke-width="1.5" stroke-dasharray="6 6" opacity=".7"/>`+
    tx(24,ym-8,`üblich ${n1(d.mittel)} GW`,{s:16,c:K.t,r:1}))}
  return o}
const gross=(v,einh,unter)=>tx(210,72,`${v}<tspan font-size="28" font-weight="650" dx="10">${einh}</tspan>`,{s:64,w:800,c:K.t})+tx(212,104,unter,{s:18});
function gWind(z){const d=z.daten,bl=a=>`<path transform="rotate(${a})" d="M-3 0 C-9 -18 -5 -48 0 -62 C4 -44 6 -18 3 0Z" fill="#e9eef4"/>`;
  return svg(364,`<path d="M97 128 L100 66 H104 L107 128Z" fill="#9fb0c0"/><g transform="translate(102 66)"><g data-r="rotor">${bl(0)}${bl(120)}${bl(240)}</g><circle r="6" fill="#c4d1dd"/></g>`+
    gross(n1(d.wert),"GW","im Schnitt über 24 Stunden")+verteilung(d,K.acc,150,176),"Wind: "+n1(d.wert)+" Gigawatt im Schnitt")}
function gSonne(z){const d=z.daten,k=Math.min(1.25,.45+.55*d.wert/(d.mittel||d.wert||1));let r="";for(let i=0;i<12;i++)r+=`<path transform="rotate(${i*30})" d="M0 -42V-${(42+18*k).toFixed(0)}" stroke="#f6c344" stroke-width="7" stroke-linecap="round"/>`;
  return svg(364,`<g transform="translate(102 70) scale(${(.72+.28*k).toFixed(2)})"><g data-r="strahl">${r}</g><circle r="30" fill="#f6c344"/></g>`+
    gross(n1(d.wert),"GW","im Schnitt über 24 Stunden")+verteilung(d,"#f6c344",150,176),"Sonne: "+n1(d.wert)+" Gigawatt im Schnitt")}

const ZEIT=(rows,X,y)=>rows.map((r,i)=>std(r[0])%6==0?tx(X(i),y,std(r[0])+" Uhr",{s:15,a:i?"middle":"start"}):"").join("");
function gMix(z){const d=z.daten,R=d.stunden;if(!R.length)return svg(364,tx(320,160,`${n1(d.wert)} GW`,{a:"middle",s:64,w:800,c:K.t})+tx(320,200,`Kohle und Gas, ${f(d.anteil)} % der Stromerzeugung`,{a:"middle",s:20})+tx(320,250,"Stundenwerte fehlen für diesen Tag",{a:"middle"}),"Kohle und Gas");
  const n=R.length,k=d.namen.length,top=R.map(r=>r.slice(1).reduce((a,b)=>a+b,0)),mx=Math.max(...top,d.last||0)*1.06,x0=46,y0=66,h=258;
  const X=i=>x0+(624-x0)*i/(n-1),Y=v=>y0+h-h*v/mx;let s="",u=R.map(()=>0);
  const schritt=mx>60?20:mx>25?10:5;for(let v=0;v<mx;v+=schritt)s+=`<path d="M${x0} ${Y(v).toFixed(1)}H624" stroke="${K.l}"/>`+tx(x0-8,Y(v)+5,v,{s:15,a:"end"});
  for(let j=0;j<k;j++){const o=u.map((v,i)=>v+R[i][j+1]);
    s+=`<path d="M${o.map((v,i)=>X(i).toFixed(1)+" "+Y(v).toFixed(1)).join(" L")} L${u.map((v,i)=>X(i).toFixed(1)+" "+Y(v).toFixed(1)).reverse().join(" L")}Z" fill="${MIX[j]}" stroke="#0e151d" stroke-width="2"/>`;u=o}
  let lx=x0;d.namen.forEach((m,j)=>{s+=`<rect x="${lx}" y="33" width="14" height="14" rx="4" fill="${MIX[j]}"/>`+tx(lx+20,46,e(m),{s:16,c:K.t});lx+=30+m.length*8.6*FS});
  s+=tx(x0-40,17,"Gigawatt je Stunde",{s:15})+ZEIT(R,X,y0+h+22);
  if(d.last)s+=st(0,`<path d="M${x0} ${Y(d.last).toFixed(1)}H624" stroke="${K.t}" stroke-width="2" stroke-dasharray="7 6"/>`+tx(620,Y(d.last)-8,`Verbrauch im Schnitt ${n1(d.last)} GW`,{s:16,w:700,c:K.t,r:1,a:"end"}));
  return svg(364,s,"Stromerzeugung je Stunde nach Quelle")}
function gNachbarn(z){const L=[...z.daten.land].filter(x=>Math.abs(x[1])>=.05).sort((a,b)=>b[1]-a[1]),mx=Math.max(1,...L.map(x=>Math.abs(x[1]))),rh=Math.min(30,270/Math.max(1,L.length)),c=345;
  let s=tx(c-14,24,"wir liefern",{s:17,a:"end"})+tx(c+14,24,"wir bekommen",{s:17})+`<path d="M${c} 36V${44+rh*L.length}" stroke="${K.l}" stroke-width="2"/>`;
  L.forEach(([n,v],i)=>{const y=42+i*rh,w=190*Math.abs(v)/mx,p=v>0;s+=`<rect x="${(p?c+2:c-2-w).toFixed(1)}" y="${y}" width="${w.toFixed(1)}" height="${rh-7}" rx="4" fill="${p?"#a497ea":"#5f7389"}"/>`+
    tx(4,y+rh/2+2,e(n),{s:16,c:K.t})+tx(p?c+w+10:c-w-10,y+rh/2+2,n1(Math.abs(v))+" GW",{s:15,c:K.t,a:p?"start":"end"})});
  const t=z.daten.saldo;s+=tx(320,352,Math.abs(t)<.5?"Unterm Strich ausgeglichen":`Unterm Strich ${n1(Math.abs(t))} GW ${t>0?"bekommen":"geliefert"}`,{a:"middle",s:20,w:750,c:K.t});return svg(364,s,"Stromaustausch mit den Nachbarländern")}
function gPreis(z){const d=z.daten,R=d.stunden,n=R.length,v=R.map(r=>r[1]),hi=Math.max(...v,d.mittel||0,1)*1.12,lo=Math.min(0,...v)*1.1,y0=118,h=206,x0=40,bw=584/n;
  const Y=x=>y0+h*(hi-x)/(hi-lo),X=i=>x0+(i+.5)*bw,im=v.indexOf(Math.max(...v));let s="";
  R.forEach((r,i)=>{const a=Y(Math.max(0,r[1])),b=Y(Math.min(0,r[1]));s+=`<rect x="${(X(i)-bw/2+1).toFixed(1)}" y="${a.toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${Math.max(1.5,b-a).toFixed(1)}" rx="3" fill="${r[1]<0?"#46c6ef":"#a497ea"}"/>`});
  s+=`<path d="M${x0} ${Y(0).toFixed(1)}H624" stroke="${K.d}" stroke-width="1.5"/>`+ZEIT(R,X,y0+h+24);
  s+=st(0,`<rect x="${(X(im)-bw/2+1).toFixed(1)}" y="${Y(v[im]).toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${(Y(0)-Y(v[im])).toFixed(1)}" rx="3" fill="${K.t}"/>`+tx(Math.min(590,Math.max(70,X(im))),Y(v[im])-8,f(v[im],1)+" ct",{s:17,w:750,c:K.t,a:"middle"}));
  if(d.mittel!=null)s+=st(0,`<path d="M${x0} ${Y(d.mittel).toFixed(1)}H624" stroke="${K.t}" stroke-width="1.5" stroke-dasharray="6 6"/>`+`<path d="M${(622-112*FS-46).toFixed(0)} 54h36" stroke="${K.t}" stroke-width="2" stroke-dasharray="6 6"/>`+tx(622,60,`üblich ${f(d.mittel,1)} ct`,{s:17,c:K.t,a:"end"}));
  s+=tx(20,60,`${f(d.wert,1)}<tspan font-size="26" font-weight="650" dx="10">ct/kWh</tspan>`,{s:58,w:800,c:K.t})+tx(22,88,"Börsenpreis im Schnitt, ohne Steuern und Netzentgelt",{s:16});return svg(364,s,"Börsenpreis je Stunde")}
// Gedankenspiel: Wind einfach, doppelt, viermal so viel, dazu Sonne, Biomasse und Wasser; Linie = Verbrauch
function gMehrwind(z){const d=z.daten,mx=Math.max(d.last,...d.balken.map(b=>b[1]))*1.05,x0=20,X=v=>x0+600*v/mx,N={1:"So war es",2:"Doppelt so viele Windräder",4:"Viermal so viele",10:"Zehnmal so viele"};
  let s=tx(20,30,"Wind, Sonne, Biomasse und Wasser im Schnitt",{s:17,c:K.t,w:650});
  d.balken.forEach(([k,v],i)=>{const y=66+i*68;s+=st(i?1:0,tx(x0,y,N[k]||k+"-mal so viele Windräder",{s:18,c:K.t})+
    `<rect x="${x0}" y="${y+8}" width="${(X(v)-x0).toFixed(1)}" height="34" rx="6" fill="${K.acc}"${i?` opacity="${[1,.88,.76,.66][i]||.66}"`:""}/>`+
    (X(v)-x0>130?tx(X(v)-12,y+33,n1(v)+" GW",{s:22,w:800,c:"#061018",a:"end"}):tx(X(v)+12,y+33,n1(v)+" GW",{s:22,w:800,c:K.t})))});
  const x=X(d.last).toFixed(1);s+=`<path d="M${x} 50V330" stroke="${K.t}" stroke-width="3" stroke-dasharray="8 6"/>`+tx(X(d.last)-8,352,`Verbrauch ${n1(d.last)} GW`,{s:17,w:750,c:K.t,a:"end"});
  return svg(364,s,"Hätten mehr Windräder gereicht?")}
function gNetz(z){const d=z.daten;return svg(364,`<g transform="translate(40 22)" fill="none" stroke="${K.bad}" stroke-width="7" stroke-linejoin="round" stroke-linecap="round"><path d="M62 0L120 100H4Z"/><path d="M62 36V66M62 83V84"/></g>`+
    gross(n1(d.wert),"GW","im Schnitt gedrosselt")+verteilung(d,K.bad,150,176,"wenig Eingriffe","viele Eingriffe"),"Eingriffe ins Stromnetz")}
function gFrequenz(z){const d=z.daten,R=d.stunden,v=R.map(r=>r[1]),a=Math.max(.12,...v.map(x=>Math.abs(x-50)))*1.15,x0=74,y0=112,h=212,s0=R[0][0],s1=R[R.length-1][0];
  const X=t=>x0+(624-x0)*(t-s0)/(s1-s0||1),Y=x=>y0+h*(50+a-x)/(2*a);let s=tx(20,60,`${f(d.wert,2)}<tspan font-size="26" font-weight="650" dx="10">Hertz</tspan>`,{s:58,w:800,c:K.t})+tx(22,88,"Netzfrequenz, am Haus gemessen",{s:16});
  for(const g of [50.1,50,49.9])s+=`<path d="M${x0} ${Y(g).toFixed(1)}H624" stroke="${g==50?K.d:K.l}" stroke-width="${g==50?2:1.5}"/>`+tx(x0-8,Y(g)+5,f(g,1),{s:15,a:"end"});
  s+=`<path d="M${R.map(r=>X(r[0]).toFixed(1)+" "+Y(r[1]).toFixed(1)).join(" L")}" fill="none" stroke="${K.acc}" stroke-width="2.5" stroke-linejoin="round"/>`;
  for(let u=0;u<24;u+=6){const r=R.find(r=>std(r[0])==u);if(r)s+=tx(X(r[0]),y0+h+24,u+" Uhr",{s:15,a:u?"middle":"start"})}
  const px=X(d.t),py=Y(d.wert),re=px>470;s+=`<circle cx="${px.toFixed(1)}" cy="${py.toFixed(1)}" r="9" fill="${d.gut?K.good:K.bad}" stroke="#0e151d" stroke-width="3"/>`+tx(px+(re?-16:16),py+6,std(d.t)+" Uhr",{s:18,w:750,c:K.t,r:1,a:re?"end":"start"});
  return svg(364,s,"Netzfrequenz im Tagesverlauf")}
// Balken im Vergleich: [Name, Wert, Farbe a = blau, b = orange, d = grau]; ab vier Balken steht der Name links daneben
function gVergleich(z){const d=z.daten,F={a:K.acc,b:"#e8743b",d:"#76849a"},n=d.balken.length,mx=Math.max(...d.balken.map(b=>Math.abs(b[1])),.1);let s=tx(20,34,e(d.kopf),{s:19,c:K.t,w:650});
  const eng=n>3,h=eng?Math.min(30,300/n-7):n>2?46:58,dy=eng?300/n:n>2?104:126,x0=eng?170:20,wm=eng?380:600;
  d.balken.forEach(([k,v,c],i)=>{const y=(eng?54:n>2?88:114)+i*dy,w=Math.max(4,wm*Math.max(0,v)/mx),t=f(v,Math.abs(v)<100&&v%1?1:0)+" "+d.einheit,g=eng?18:n>2?26:30,innen=!eng&&w>120+t.length*13;
    s+=(eng?tx(x0-10,y+h/2+6,e(k),{s:17,c:K.t,a:"end"}):tx(20,y-14,e(k),{s:19,c:K.t}))+`<rect x="${x0}" y="${y.toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" rx="${eng?5:8}" fill="${F[c]}"/>`+
      tx(innen?x0+w-16:x0+w+12,y+h/2+g*.36,t,{s:g,w:800,c:innen?"#061018":K.t,a:innen?"end":"start"})});
  return svg(364,s,d.kopf)}
// Wind und Sonne an den letzten drei Wochen, die Serie ist hell
function gTage(z){const d=z.daten,n=d.werte.length,mx=Math.max(...d.werte.map(w=>w[1]),d.mittel)*1.08,bw=600/n,Y=v=>320-250*v/mx;let s=tx(20,34,"Wind und Sonne je Tag, Gigawatt im Schnitt",{s:19,c:K.t,w:650});
  d.werte.forEach(([t,v],i)=>{const y=Y(v);s+=`<rect x="${(20+i*bw+2).toFixed(1)}" y="${y.toFixed(1)}" width="${(bw-4).toFixed(1)}" height="${Math.max(2,320-y).toFixed(1)}" rx="4" fill="${i>=n-d.n?K.acc:"#3a4b5e"}"/>`;
    if((n-1-i)%5==0)s+=tx(20+(i+.5)*bw,346,datum(t,{day:"numeric",month:"numeric"}),{s:15,a:i==n-1?"end":"middle"})});
  s+=`<path d="M20 ${Y(d.mittel).toFixed(1)}H620" stroke="${K.t}" stroke-width="2" stroke-dasharray="7 6"/>`+tx(24,Y(d.mittel)-8,`üblich ${n1(d.mittel)} GW`,{s:16,c:K.t,r:1});return svg(364,s,"Wind und Sonne an den letzten Tagen")}
const wieGut=p=>p==null?["–",K.d]:p>=80?["sehr gut",K.good]:p>=60?["eher gut",K.good]:p<20?["sehr schlecht",K.bad]:p<=40?["eher schlecht",K.bad]:["mittel",K.mid];
function gFazit(z){const d=z.daten;let s="";const N=d.noten||{};
  [["ws_pct","Wind und Sonne"],["fossil_pct","Kohle und Gas"],["preis","Preis"]].forEach(([k,t],i)=>{const [w,c]=wieGut(N[k]),x=20+i*205;
    s+=st(0,`<rect x="${x}" y="8" width="192" height="84" rx="14" fill="#131f2b" stroke="${K.l}"/><circle cx="${x+24}" cy="64" r="9" fill="${c}"/>`+tx(x+16,37,t,{s:16})+tx(x+42,71,w,{s:22,w:800,c:K.t}))});
  if(d.jahr){const J=d.jahr,d0=Date.parse(J[0][0]),wt=(new Date(d0).getUTCDay()+6)%7,cell=600/54;let mon=-1;s+=tx(20,124,"Jeder Tag seit einem Jahr",{s:17,c:K.t,w:650});
    J.forEach(([t,p,stufe],i)=>{const nr=Math.round((Date.parse(t)-d0)/864e5)+wt,x=20+Math.floor(nr/7)*cell,y=158+nr%7*(cell*1.9),l=i==J.length-1,dt=new Date(t+"T12:00Z");
      if(dt.getUTCDate()<=7&&nr%7==0&&dt.getUTCMonth()!=mon){mon=dt.getUTCMonth();if(x<590)s+=tx(x,150,dt.toLocaleDateString("de-DE",{month:"short",timeZone:"UTC"}).replace(".",""),{s:13})}
      s+=`<rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${(cell-2).toFixed(1)}" height="${(cell*1.9-2).toFixed(1)}" rx="2.5" fill="${p==null?"#1a2531":KAL[stufe]}"${l?` stroke="#fff" stroke-width="3"`:""}><title>${e(datum(t,{day:"numeric",month:"long",year:"numeric"}))}: ${p==null?"keine Daten":p+" von 100 Punkten"}</title></rect>`});
    const kx=30+62*FS;s+=tx(20,344,"schlecht",{s:15});KAL.forEach((c,i)=>s+=`<rect x="${(kx+i*24).toFixed(0)}" y="332" width="20" height="14" rx="3" fill="${c}"/>`);s+=tx(kx+126,344,"gut",{s:15})+`<rect x="${(kx+178).toFixed(0)}" y="331" width="14" height="16" rx="3" fill="none" stroke="#fff" stroke-width="2.5"/>`+tx(kx+200,344,"dieser Tag",{s:15});}
  else s+=tx(320,200,`${f(d.ws_pct)} % aus Wind und Sonne`,{a:"middle",s:30,w:800,c:K.t});
  return svg(358,s,"Fazit und Jahresübersicht")}
const G={start:gStart,wind:gWind,sonne:gSonne,mix:gMix,nachbarn:gNachbarn,preis:gPreis,mehrwind:gMehrwind,netz:gNetz,frequenz:gFrequenz,vergleich:gVergleich,tage:gTage,fazit:gFazit};

/* ---------- Ablauf ---------- */
let B=null,P=[],au=null,uhr=0,uhrAb=0,laeuft=false,akt=-1,satz=-1,raf=0,R={},pose={},blinz=0,mount=null,fehler=null,laedt=null,angefangen=false;
// Zeiten der Szenen aus den Zeiten der Sätze
function plan(b){let i=0;return b.szenen.map((z,k)=>{const a=b.zeiten[i],j=i;i+=z.saetze.length;const naechste=b.zeiten[i];return{ab:a[0],bis:naechste?naechste[0]:b.dauer,erster:j}})}
const satzBei=(b,t)=>{let i=0;while(i+1<b.zeiten.length&&t>=b.zeiten[i+1][0]-.12)i++;return i};
const szeneBei=(p,i)=>{let k=0;while(k+1<p.length&&i>=p[k+1].erster)k++;return k};
const mitTon=()=>!!(B&&B.mp3&&au&&!au._kaputt);
const zeit=()=>mitTon()?au.currentTime:laeuft?uhr+(performance.now()-uhrAb)/1000:uhr;
function ton(){if(!au){au=new Audio();au.preload="auto";
    au.onended=()=>{laeuft=false;angefangen=false;knopf()};
    au.onpause=()=>{if(mitTon()&&!au.ended){laeuft=false;knopf()}};au.onplay=()=>{laeuft=true;knopf()};
    au.onerror=()=>{if(!au.getAttribute("src"))return;au._kaputt=true;if(laeuft){uhrAb=performance.now()}hinweis()}}return au}
const los=()=>{const p=au.play();if(p)p.catch(x=>{if(x&&x.name=="NotSupportedError"){au._kaputt=true;uhrAb=performance.now();hinweis()}else if(x&&x.name=="NotAllowedError"){laeuft=false;knopf()}})};
function quelle(u){const a=ton();if(a.getAttribute("src")!=u){a._kaputt=false;a.src=u}}
function spiele(an){if(!B)return;angefangen=an||angefangen;
  if(an){if(zeit()>=B.dauer-.2)springe(0);satz=-1;   // Satz neu setzen: vorher stand dort „Tippe auf Abspielen“
    if(mitTon()){laeuft=true;los()}
    else{uhrAb=performance.now();laeuft=true}}
  else{if(mitTon())au.pause();else uhr=zeit();laeuft=false}
  knopf();lauf()}
function springe(t){uhr=t;uhrAb=performance.now();if(mitTon()){try{au.currentTime=t}catch(x){}}satz=-1;takt(performance.now())}
function knopf(){const b=q("#v-bericht .brplay");if(!b)return;const z=zeit(),neu=!laeuft&&(z<.05||z>=(B?B.dauer:0)-.2);
  b.innerHTML=laeuft?`<svg viewBox="0 0 24 24"><path d="M6 4h4v16H6zM14 4h4v16h-4z"/></svg>Pause`:`<svg viewBox="0 0 24 24"><path d="M6 3l15 9-15 9z"/></svg>${neu?"Abspielen":"Weiter"}`}
function hinweis(){const h=q("#v-bericht .brton");if(h)h.textContent=mitTon()?"":"Die Stimme ist gerade nicht verfügbar, der Bericht läuft mit Untertiteln. "}

function zeigeSzene(k){akt=k;FS=innerWidth<760?1.28:1;const z=B.szenen[k],el=q("#v-bericht .brscr");if(!el)return;
  el.innerHTML=`<h3>${e(z.titel)}<span>${e(datum(B.tag,{weekday:"short",day:"numeric",month:"short"}))}</span></h3>`+(G[z.art]?G[z.art](z):"");
  R.rotor=el.querySelector('[data-r="rotor"]');R.strahl=el.querySelector('[data-r="strahl"]');
  document.querySelectorAll("#v-bericht .brseg button").forEach((b,i)=>b.classList.toggle("on",i==k))}
function zeigeSatz(i){satz=i;const k=szeneBei(P,i);if(k!=akt)zeigeSzene(k);const n=i-P[k].erster,ruhe=!angefangen;
  document.querySelectorAll("#v-bericht .brscr .st").forEach(g=>g.classList.toggle("on",ruhe||+g.dataset.s<=n||+g.dataset.s>=B.szenen[k].saetze.length&&n==B.szenen[k].saetze.length-1));
  const c=q("#v-bericht .brcap");if(c)c.textContent=ruhe?"Tippe auf „Abspielen“, dann erkläre ich dir den Tag.":B.szenen[k].saetze[n]}

const zu=(k,v,a)=>pose[k]=(pose[k]==null?v:pose[k]+(v-pose[k])*a);
function takt(now){
  if(!B||!R.kopf)return;const t=Math.min(zeit(),B.dauer),i=satzBei(B,t);if(i!=satz)zeigeSatz(i);
  if(laeuft&&!mitTon()&&t>=B.dauer){laeuft=false;angefangen=false;uhr=B.dauer;knopf()}
  document.querySelectorAll("#v-bericht .brseg i b").forEach((b,k)=>{const p=P[k];b.style.width=Math.max(0,Math.min(100,100*(t-p.ab)/(p.bis-p.ab)))+"%"});
  const z=B.szenen[akt],s=now/1000,rede=laeuft&&t>=B.zeiten[i][0]&&t<=B.zeiten[i][1];
  // Mund: 25 Werte je Sekunde, dazwischen weich; ohne Ton eine einfache Sprechbewegung
  let o=0,b=.6;if(rede){if(B.mund){const x=t*B.fps,j=Math.floor(x),g=n=>[+(B.mund[2*n]||0)/9,+(B.mund[2*n+1]||4)/9],u=g(j),v=g(j+1),w=x-j;o=u[0]+(v[0]-u[0])*w;b=u[1]+(v[1]-u[1])*w}
    else{o=Math.abs(Math.sin(s*9))*(.5+.4*Math.sin(s*3.1));b=.5+.4*Math.sin(s*5)}}
  zu("o",o,.55);zu("b",b,.35);zu("l",z.laune==0?.3:z.laune*.9,.06);
  R.mund.setAttribute("d",mundPfad(Math.max(0,pose.o),pose.b,pose.l));
  R.licht.setAttribute("opacity",(.3+.7*pose.o).toFixed(2));
  // Blick: am Satzanfang zum Schirm, sonst in die Kamera; Lider und Brauen nach Laune
  const zum=rede&&t-P[akt].ab<1.8&&akt>0,seit=q("#v-bericht .brst").clientWidth>=720;zu("bx",zum?(seit?8:0):2*Math.sin(s*.7),.12);zu("by",zum?(seit?1:-7):1.5*Math.sin(s*.9),.12);
  R.blick.setAttribute("transform",`translate(${pose.bx.toFixed(1)} ${pose.by.toFixed(1)})`);
  if(now>blinz+150)blinz=now+1800+Math.random()*3200;const lid=now>blinz?Math.max(.08,Math.abs(1-(now-blinz)/75)):1;
  for(const [n,x] of [["augL",168],["augR",232]])R[n].setAttribute("transform",`translate(${x} 155) scale(1 ${lid.toFixed(2)})`);
  const br=(z.laune<0?6:0)*1,hoch=-4*pose.o;R.braL.setAttribute("transform",`translate(0 ${hoch.toFixed(1)}) rotate(${-br*2} 168 131)`);R.braR.setAttribute("transform",`translate(0 ${hoch.toFixed(1)}) rotate(${br*2} 232 131)`);
  // Kopf und Körper
  zu("kr",(rede?2.6*Math.sin(s*1.7)+1.4*Math.sin(s*2.9):1.2*Math.sin(s*.8))+(zum&&seit?4:0),.1);
  R.kopf.setAttribute("transform",`translate(0 ${(2*Math.sin(s*1.6)-3*pose.o).toFixed(1)}) rotate(${pose.kr.toFixed(2)} 200 240)`);
  R.korper.setAttribute("transform",`translate(0 ${(1.5*Math.sin(s*1.6)).toFixed(1)})`);
  // Arme: Grundhaltung auf dem Pult; zeigt am Anfang einer Szene zum Schirm, gestikuliert beim Reden
  const n=i-P[akt].erster,gruss=rede&&akt==0&&n==0;
  let ra=-18,ru=58,la=18,lu=-58;
  if(gruss){ra=-138;ru=-24+22*Math.sin(s*9)}
  else if(zum){ra=seit?-92:-128;ru=seit?-14:-18}
  else if(rede&&n%2==1){ra=-38;ru=-74+12*Math.sin(s*2.6)}
  else if(rede){la=36;lu=72+12*Math.sin(s*2.3);ra=-22;ru=52}
  zu("ra",ra,.11);zu("ru",ru,.13);zu("la",la,.1);zu("lu",lu,.1);
  R.armR.setAttribute("transform",`translate(282 300) rotate(${pose.ra.toFixed(1)})`);R.unterR.setAttribute("transform",`translate(0 70) rotate(${pose.ru.toFixed(1)})`);
  R.armL.setAttribute("transform",`translate(118 300) rotate(${pose.la.toFixed(1)})`);R.unterL.setAttribute("transform",`translate(0 70) rotate(${pose.lu.toFixed(1)})`);
  if(R.rotor)R.rotor.setAttribute("transform",`rotate(${(s*(8+6*Math.min(z.daten.wert,45))%360).toFixed(1)})`);
  if(R.strahl)R.strahl.setAttribute("transform",`rotate(${(s*8%360).toFixed(1)})`)}
// Schleife nur, solange die Seite offen und sichtbar ist
function lauf(){if(raf)return;const schritt=now=>{raf=0;if(!mount||q("#v-bericht").hidden||document.hidden)return;takt(now);raf=requestAnimationFrame(schritt)};raf=requestAnimationFrame(schritt)}

// Kopfzeile: Tag davor/danach, Tippen auf das Datum öffnet den Kalender. b = {tag, zurueck, vor, erster, letzter}
const kopf=b=>`<div class="brtop"><button class="brnav" data-t="${e(b.zurueck||"")}" ${b.zurueck?"":"disabled"} aria-label="Tag davor">‹</button>
    <label class="brtag"><h2>${e(datum(b.tag,{weekday:"long",day:"numeric",month:"long",...(b.letzter&&b.letzter.slice(0,4)!=b.tag.slice(0,4)?{year:"numeric"}:{})}))}<small><span class="brvor">${e(vorTagen(b.tag))}</span> · Tag wählen</small></h2>
    <input type="date" aria-label="Tag wählen" value="${e(b.tag)}" min="${e(b.erster||"")}" max="${e(b.letzter||"")}"></label>
    <button class="brnav" data-t="${e(b.vor||"")}" ${b.vor?"":"disabled"} aria-label="Tag danach">›</button></div>`;
function kopfAn(el){el.querySelectorAll(".brnav").forEach(b=>b.onclick=()=>{if(b.dataset.t)hole(b.dataset.t)});
  const i=el.querySelector(".brtag input");i.onclick=()=>{try{i.showPicker()}catch(x){}};
  i.onchange=()=>{if(i.value&&i.value>=i.min&&i.value<=i.max)hole(i.value)}}
// Ein älterer Tag wird gerade gerechnet und gesprochen: Fortschritt zeigen, bis er fertig ist
const SCHRITTE=[[0,"Daten holen"],[58,"Text schreiben"],[60,"Einsprechen"]];
async function warte(b,nr){const el=q("#v-bericht"),tag=b.tag;
  el.innerHTML=`<div class="br">${kopf(b)}<div class="brst brwart"><div class="brfig">${figur("br")}</div><div class="brlad" role="status"><h3></h3>
    <div class="brbalken" role="progressbar" aria-valuemin="0" aria-valuemax="100"><b></b></div><p><span class="brpro"></span><span class="brwas"></span></p>
    <ol>${SCHRITTE.map(x=>`<li>${x[1]}</li>`).join("")}</ol></div></div></div>`;
  kopfAn(el);
  const zeig=s=>{const l=el.querySelector(".brlad"),ende=s.fertig;l.querySelector("h3").textContent=ende?"Diesen Tag kann ich nicht erklären":"Diesen Tag muss ich erst ausrechnen";
    l.querySelector(".brbalken b").style.width=s.prozent+"%";l.querySelector(".brbalken").setAttribute("aria-valuenow",s.prozent);
    l.querySelector(".brpro").textContent=ende?"":s.prozent+" % ";l.querySelector(".brwas").textContent=s.text||"";l.classList.toggle("ende",!!ende);
    l.querySelectorAll("li").forEach((x,i)=>x.className=s.prozent>=(SCHRITTE[i+1]||[100])[0]?"fertig":s.prozent>=SCHRITTE[i][0]?"an":"")};
  zeig(b.arbeit);
  if(b.arbeit.fertig){if(laedt==nr)laedt=null;return}
  for(let weg=0;;){await new Promise(r=>setTimeout(r,1000));if(laedt!=nr)return;if(document.hidden)continue;
    try{const s=await api("bericht/stand?tag="+encodeURIComponent(tag));if(laedt!=nr)return;weg=0;if(s.fertig){hole(tag);return}zeig(s)}
    catch(x){if(laedt!=nr)return;if(++weg>5)el.querySelector(".brwas").textContent="Keine Verbindung, ich versuche es weiter"}}}

function aufbau(){const el=q("#v-bericht");mount=B.tag+B.kennung+B.ton;
  el.innerHTML=`<div class="br">${kopf(B)}
   <div class="brst"><div class="brscr"></div><div class="brcap"></div><div class="brfig">${figur("br")}</div></div>
   <div class="brctl"><button class="brplay"></button><div class="brseg">${B.szenen.map((z,i)=>`<button data-k="${i}" aria-label="${e(z.titel)}"><i><b></b></i><span>${e(z.titel)}</span></button>`).join("")}</div></div>
   <div class="brnote"><span class="brton"></span>${B.wartet&&!B.vor?"Für den Tag danach haben noch nicht alle Kraftwerke gemeldet, er folgt automatisch. ":""}${B.fehlt.length?`Für diesen Tag fehlen: ${e(B.fehlt.join(", "))}. `:""}<details><summary>So entsteht der Bericht</summary>
    Volt nennt höchstens vier Dinge, die an dem Tag am meisten auffielen, möglichst von beiden Seiten und nicht jeden Tag dieselben. Das Übrige war weniger auffällig, oder die Daten fehlen.<br>
    Drei Fragen zählen gleich viel: Welcher Anteil des Stroms kam aus Wind und Sonne? Welcher aus Kohle und Gas? Was kostete der Strom an der Börse? Für jede Frage zählt, wie viele der letzten ${f(B.vergleichstage)} Tage schlechter waren.
    Alle Tage werden danach sortiert und in fünf gleich große Gruppen geteilt, von „sehr gut“ bis „sehr schlecht“. Fehlt der Preis, zählen nur die beiden anderen Fragen. Das Urteil vergleicht also mit dem letzten Jahr, nicht mit einem Ziel. „Für die Jahreszeit“ heißt: verglichen mit den Tagen, die im Kalender höchstens sechs Wochen entfernt liegen. Alles andere zählt nicht mit.<br>
    Mehr Windräder heißt hier: gleiches Wetter, entsprechend mehr Strom. Der Speicher- und der Kernkraft-Vergleich rechnen mit vollen Speichern und voller Leistung. Import heißt nicht automatisch Mangel, oft ist Strom von nebenan nur billiger. Geldbeträge sind mit dem deutschen Börsenpreis jeder Viertelstunde gerechnet, Einkauf minus Verkauf, nicht mit dem Preis für Haushalte.<br>
    „Osten“ ist das Netzgebiet von 50Hertz: Brandenburg, Berlin, Mecklenburg-Vorpommern, Sachsen, Sachsen-Anhalt, Thüringen und Hamburg. Nur für Brandenburg gibt es keine eigenen Tageszahlen. Üblich heißt: Durchschnitt der letzten 365 Tage im selben Gebiet.<br>
    Ältere Tage bis ein Jahr zurück rechnet Volt erst, wenn du sie aufschlägst, immer nach den heutigen Regeln.<br>
    Solarstrom, der direkt in den Häusern verbraucht wird, fehlt in den Zahlen. Quellen: SMARD (Bundesnetzagentur), Energy-Charts (Fraunhofer ISE), netztransparenz.de (Netzeingriffe), eigene Messung (Frequenz). Text aus festen Regeln, Stimme „Thorsten“ (Piper) auf dem Pi.</details></div></div>`;
  R={};el.querySelectorAll(".brfig [data-r]").forEach(x=>R[x.dataset.r]=x);pose={};akt=satz=-1;
  el.querySelector(".brplay").onclick=()=>spiele(!laeuft);
  kopfAn(el);
  el.querySelectorAll(".brseg button").forEach(b=>b.onclick=()=>{angefangen=true;springe(P[+b.dataset.k].ab+.01);if(!laeuft)spiele(true)});
  hinweis();knopf();takt(performance.now());lauf()}

async function hole(tag){
  if(laeuft)spiele(false);const nr=laedt={};
  try{const b=await api("bericht"+(tag?"?tag="+encodeURIComponent(tag):""));if(laedt!=nr)return;fehler=null;
    if(b.arbeit){B=null;mount=null;warte(b,nr);return}
    B=b;P=plan(b);uhr=0;
    if(b.mp3)quelle(b.mp3);
    angefangen=false;if(mitTon())try{au.currentTime=0}catch(x){}
    aufbau()}
  catch(x){if(laedt!=nr)return;fehler=x;if(!B)q("#v-bericht").innerHTML=`<div class="card"><h2>Tagesbericht Energiewende</h2><p class="muted">${x.message=="404"?"Der erste Bericht entsteht gerade. Das dauert ein paar Minuten.":"Der Bericht lässt sich gerade nicht laden."}</p></div>`}
  laedt=null}
window.renderBericht=()=>{if(laedt)return;if(B&&mount&&q("#v-bericht .brscr")){lauf();auffrischen();return}hole()};

// Seite bleibt offen (Fernseher, Web-App im Speicher): „gestern“ nachführen und neuen Bericht oder nachgereichten Ton holen
async function auffrischen(){if(!B&&!laedt&&!document.hidden&&fehler&&!q("#v-bericht").hidden){hole();return}   // noch kein Bericht oder Ladefehler: neu versuchen
  if(!B||!mount||q("#v-bericht").hidden||document.hidden||laeuft||laedt)return;
  const w=q("#v-bericht .brvor");if(w)w.textContent=vorTagen(B.tag);
  if(B.vor)return;                                        // ein älterer Tag wurde bewusst aufgeblättert
  try{const k=await api("bericht/kurz");if(!laeuft&&!laedt&&veraltet(B,k,angefangen))hole()}catch(x){}}
const veraltet=(b,k,mitten)=>k.tag!=b.tag||(!mitten&&k.mp3!=b.mp3);
setInterval(auffrischen,3*60e3);

// Seite verlassen: anhalten, und beim nächsten Öffnen wieder mit dem neuesten Tag beginnen
document.addEventListener("kp:render",x=>{const v=x.detail.view;if(v=="bericht")return;if(laeuft){spiele(false);if(au)au.pause();laeuft=false}laedt=null;if(!B||B.vor){B=null;mount=null}});
document.addEventListener("visibilitychange",()=>{if(!document.hidden&&mount&&!q("#v-bericht").hidden){lauf();auffrischen()}});
window.BERICHT={figur,mundPfad,plan,satzBei,szeneBei,vorTagen,veraltet,G};
if(typeof view!="undefined"&&view=="bericht")window.renderBericht();
})();
