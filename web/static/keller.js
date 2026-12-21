// Kachel "Keller" (Lüfter, Klima, Wassermelder, Gartenpumpe) und Lüftersymbol im Keller-Schnitt der Startseite.
// Daten: api("keller") alle 10 s. Knöpfe: POST api/keller/fan {action:"1h"|"stop"|"auto"}, POST api/keller/ack.
// window.KELLER hält den letzten Stand; das Hausbild (cellarSVG) zeichnet daraus den Lüfter und bei Alarm eine Pfütze.
(function () {
  let T = 0;
  try { const c = JSON.parse(localStorage.getItem("kp_keller_v1") || "null"); if (c && Date.now() - c.t < 3600e3) window.KELLER = c.d } catch (e) { }
  const css = `
#box-keller .kh{display:flex;justify-content:space-between;align-items:baseline;gap:8px}
#box-keller .kh h2{margin:0}
#box-keller .pill{font-size:12.5px;font-weight:700;padding:3px 10px;border-radius:20px;background:color-mix(in srgb,var(--text) 8%,transparent);white-space:nowrap}
#box-keller .pill.on{background:color-mix(in srgb,var(--green) 22%,transparent);color:var(--green)}
#box-keller .pill.on i{display:inline-block;font-style:normal;animation:stspin 1.6s linear infinite}
#box-keller .kg{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:10px 0 6px}
#box-keller .kl{font-size:11.5px;color:var(--dim);margin:8px 0 2px;text-transform:uppercase;letter-spacing:.04em}
#box-keller .why{font-size:13.5px;margin:8px 0}
#box-keller .alarm{background:color-mix(in srgb,var(--red) 16%,transparent);border:1px solid var(--red);border-radius:12px;padding:10px 12px;margin:10px 0;font-weight:650}
#box-keller .alarm small{display:block;font-weight:500;margin-top:3px}
#box-keller .row{display:flex;justify-content:space-between;gap:12px;font-size:13.5px;margin:3px 0}#box-keller .row b{text-align:right}
#box-keller .btns{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
#box-keller .kb{all:unset;cursor:pointer;padding:9px 14px;border-radius:12px;background:var(--card);border:1px solid var(--line);font-weight:650;font-size:14px}
#box-keller .kb:active{opacity:.7}
#box-keller .kb.red{border-color:var(--red);color:var(--red)}
.kpud{animation:kpud 2s ease-in-out infinite}@keyframes kpud{50%{opacity:.45}}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  const f1 = (v, d = 1) => v == null ? "–" : (+v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
  const hm = t => new Date(t * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  const tile = (ic, lab, v, unit, d = 1) => `<div class="wt"><span class="i">${ic}</span><b>${f1(v, d)}<small>${unit}</small></b><span>${lab}</span></div>`;

  function html(d) {
    if (!d) return `<h2>🌀 Keller</h2><p class="muted">wird geladen…</p>`;
    const m = d.m || {}, s = d.status || {}, man = s.manual;
    if (!d.online) return `<div class="kh"><h2>🌀 Keller</h2><span class="pill">offline</span></div>
      <p class="why">Die Keller-Steuerung meldet sich ${d.age ? "seit " + Math.round(d.age / 60) + " min " : ""}nicht. Lüfter und Pumpe sind dann aus.</p>`;
    const on = m.fan_on == 1;
    let o = `<div class="kh"><h2>🌀 Keller</h2><span class="pill ${on ? "on" : ""}">${on ? "<i>🌀</i> Lüfter läuft" : "Lüfter aus"}</span></div>`;
    if (m.water_alarm == 1) o += `<div class="alarm">💧 Wasser im Keller! Gartenpumpe gesperrt${s.alarm_since ? " seit " + hm(s.alarm_since) : ""}
      <small>${m.water_wet == 1 ? "Der Fühler ist noch nass. Quittieren geht erst, wenn er trocken ist." : "Der Fühler ist wieder trocken. Nach dem Nachsehen bitte quittieren, dann bekommt die Pumpe wieder Strom."}</small>
      ${m.water_wet == 1 ? "" : `<div class="btns"><button class="kb red" data-ack>Alarm quittieren</button></div>`}</div>`;
    o += `<div class="kl">Keller</div><div class="kg">${m.sensor_ok == 1 ? tile("🌡️", "Temperatur", m.temp, " °C") + tile("💧", "Feuchte", m.humidity, " %", 0) + tile("☁️", "Taupunkt", m.dew_in, " °C")
      : `<div class="wt" style="grid-column:1/-1"><b style="font-size:14px">Fühler antwortet nicht</b><span>Kabel am BME280 prüfen. Automatik ist so lange aus.</span></div>`}</div>`;
    o += `<div class="kl">Draußen (DWD)</div><div class="kg">${tile("🌡️", "Temperatur", m.temp_out, " °C") + tile("💧", "Feuchte", m.humidity_out, " %", 0) + tile("☁️", "Taupunkt", m.dew_out, " °C")}</div>`;
    o += `<p class="why">${on ? "▶ " : "⏸ "}${esc(s.fan_reason || "")}</p>`;
    o += `<div class="row"><span>Wasserfühler</span><b style="color:${m.water_wet == 1 ? "var(--red)" : "var(--green)"}">${m.water_wet == 1 ? "nass" : "trocken"}</b></div>`;
    o += `<div class="row"><span>Gartenpumpe</span><b>${!s.pump_enabled ? "noch nicht angeschlossen" : m.pump_on == 1 ? "hat Strom" : "gesperrt"}</b></div>`;
    const b = [];
    if (!(man && man.mode == "on")) b.push(`<button class="kb" data-a="1h">🌀 1 Stunde lüften</button>`);
    if (on || (man && man.mode == "on")) b.push(`<button class="kb" data-a="stop">⏹ Stopp</button>`);
    if (man) b.push(`<button class="kb" data-a="auto">Zurück zur Automatik</button>`);
    o += `<div class="btns">${b.join("")}</div>`;
    return o;
  }

  async function post(url, body) {
    await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: body ? JSON.stringify(body) : undefined });
    setTimeout(() => load(true), 3500);   // der Dienst holt Befehle alle 3 s ab
  }

  function paint() {
    const el = document.getElementById("box-keller"); if (!el) return;
    const h = html(window.KELLER); if (el.dataset.h === h) return;
    el.dataset.h = h; el.innerHTML = h;
    el.querySelectorAll("[data-a]").forEach(x => x.onclick = () => { x.disabled = true; x.style.opacity = .5; post("api/keller/fan", { action: x.dataset.a }) });
    const a = el.querySelector("[data-ack]"); if (a) a.onclick = () => { if (confirm("Wasseralarm quittieren? Die Pumpe bekommt danach wieder Strom.")) post("api/keller/ack") };
  }

  async function load(force) {
    if (!force && Date.now() - T < 10e3) return paint();
    T = Date.now();
    const key = k => k ? [k.online, k.m && k.m.fan_on, k.m && k.m.water_alarm].join() : "";
    const before = key(window.KELLER);
    try { window.KELLER = await api("keller"); localStorage.setItem("kp_keller_v1", JSON.stringify({ t: Date.now(), d: window.KELLER })) } catch (e) { }
    paint();
    // Lüfter oder Alarm hat sich geändert: Hausbild gleich neu zeichnen, nicht erst beim nächsten 10-s-Takt
    if (key(window.KELLER) !== before && typeof render === "function") setTimeout(render, 0);
  }
  document.addEventListener("kp:render", e => { if (e.detail.view == "home") load() });
  // Lüfterrad und Luftstrom im Hausbild bewegen: per JavaScript statt SMIL/CSS, weil Safari/iPhone diese in der
  // neu eingesetzten Szene nicht abspielte. Kostet nichts, wenn der Lüfter aus ist (keine Elemente) oder die Seite verdeckt ist.
  (function spin(t) {
    const a = (t * .26) % 360, off = (14 - (t * .02) % 14).toFixed(1);
    for (const g of document.querySelectorAll(".kfan.on .kfrot")) g.setAttribute("transform", "rotate(" + a.toFixed(1) + ")");
    for (const p of document.querySelectorAll(".kfan.on .kfair")) p.setAttribute("stroke-dashoffset", off);
    requestAnimationFrame(spin);
  })(0);
})();
