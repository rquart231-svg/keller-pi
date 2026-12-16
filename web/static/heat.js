// Box "Heizung" (Viessmann über Home Assistant/ViCare) und Hinweis-Zeile ("Waschmaschine heute am besten …").
// Daten: api("heat") (Live-Werte + Gas 7 Tage, 60 s zwischengespeichert), api("hints") (15 min).
(function () {
  const S = { heat: null, hints: null, t: 0, th: 0 };
  // Letzte Werte im Browser merken: beim Öffnen sofort zeigen statt "lädt" (kein Springen), dann im Hintergrund auffrischen
  try { const c = JSON.parse(localStorage.getItem("kp_heat_v1") || "null"); if (c && Date.now() - c.t < 6 * 3600e3) { S.heat = c.heat; S.hints = c.hints } } catch (e) { }
  const save = () => { try { localStorage.setItem("kp_heat_v1", JSON.stringify({ t: Date.now(), heat: S.heat, hints: S.hints })) } catch (e) { } };
  const NA = new Set(["unavailable", "unknown", "none", "null", ""]);
  const ok = x => x != null && !NA.has(String(x).toLowerCase());   // Rohzustände aus Home Assistant nie anzeigen
  const css = `
#box-heat .ht{display:flex;gap:14px;align-items:flex-end;margin:2px 0 10px}
#box-heat .gas b{font-size:30px;font-weight:780;font-variant-numeric:tabular-nums;line-height:1}
#box-heat .gas b small{font-size:14px;color:var(--dim);font-weight:500;margin-left:2px}
#box-heat .gas span{display:block;font-size:12px;color:var(--dim);margin-top:3px}
#box-heat svg{flex:1;min-width:0;height:58px;display:block}
#box-heat .hg{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:0 0 8px}
#box-heat .hl{font-size:13.5px;color:var(--text);margin:4px 0}
#box-heat .err{color:var(--red);font-weight:650;font-size:13.5px;margin:4px 0}
#box-heat .foot{font-size:11.5px;color:var(--dim);margin-top:6px}
#box-heat .hst{font-size:12px;font-weight:650;text-transform:none;letter-spacing:0;margin-left:8px}
#box-heat .hst.ok{color:var(--green)}#box-heat .hst.gelb{color:var(--yellow)}#box-heat .hst.rot{color:var(--red)}#box-heat .hst.off{color:var(--dim)}
#box-hint{margin:-2px 4px 10px;font-size:13.5px;color:var(--text);display:flex;flex-direction:column;gap:3px}
#box-hint .small{margin-left:4px}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  const f1 = (v, d = 1) => v == null ? "–" : (+v).toLocaleString("de-DE", { minimumFractionDigits: d, maximumFractionDigits: d });
  const tile = (ic, lab, v, unit, cls = "ok", d = 0) =>
    `<div class="wt ${cls}"><span class="i">${ic}</span><b>${f1(v, d)}<small>${unit}</small></b><span>${lab}</span></div>`;

  function gasChart(g7, fac) {
    if (!g7 || !g7.length) return "";
    const W = 210, H = 58, n = g7.length, bw = W / n, vals = g7.map(x => x.v == null ? null : x.v * fac);
    const mx = Math.max(1, ...vals.filter(v => v != null));
    let s = "";
    g7.forEach((x, i) => {
      const v = vals[i], h = v == null ? 0 : Math.max(1.5, v / mx * (H - 16)), last = i == n - 1;
      const d = new Date(x.day + "T12:00:00");
      s += `<rect x="${(i * bw + 3).toFixed(1)}" y="${(H - 12 - h).toFixed(1)}" width="${(bw - 6).toFixed(1)}" height="${h.toFixed(1)}" rx="2" fill="${last ? "var(--loss)" : "var(--dim)"}" opacity="${last ? .95 : .35}"><title>${d.toLocaleDateString("de-DE", { weekday: "short", day: "2-digit", month: "2-digit" })}: ${v == null ? "keine Daten" : f1(v) + " kWh"}</title></rect>`;
      s += `<text x="${(i * bw + bw / 2).toFixed(1)}" y="${H - 1}" font-size="9" text-anchor="middle" fill="var(--dim)">${last ? "heute" : d.toLocaleDateString("de-DE", { weekday: "short" }).slice(0, 2)}</text>`;
    });
    return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Gas letzte 7 Tage">${s}</svg>`;
  }

  function html() {
    const h = S.heat;
    const head = (cls, txt) => `<h2>🔥 Heizung<span class="hst ${cls}">● ${txt}</span><span class="wac">Viessmann</span></h2>`;
    if (!h) return head("off", "lädt") + `<div class="small">Lade Heizungswerte…</div>`;
    if (h.status == "no_token") return head("off", "nicht verbunden") + `<div class="small">Zugangsschlüssel für Home Assistant fehlt noch auf dem Pi. Danach erscheinen hier Gas, Temperaturen, Druck und Störungen.</div>`;
    if (h.status == "ha_error") return head("off", "HA nicht erreichbar") + `<div class="small">Home Assistant antwortet nicht (${esc(h.error || "")}).</div>`;
    if (h.status == "no_entities") return head("off", "keine Werte") + `<div class="small">In Home Assistant wurden keine Viessmann-Werte gefunden (ViCare-Integration prüfen).</div>`;
    const v = h.values || {}, u = h.units || {}, fac = h.gas_kwh_factor || 1;
    const off = h.status == "offline", errs = (h.errors || []).filter(e => ok(e.state));
    const ps = h.pressure_state, pl = h.pressure_limits || {};
    const [cls, txt] = errs.length ? ["rot", "Störung"] : ps == "rot" ? ["rot", "Druck zu niedrig"] : ps == "gelb" ? ["gelb", "Druck prüfen"]
      : off ? ["off", "ohne Internet keine Werte"] : ["ok", "läuft normal"];
    const gas = v.gas_today, gasKwh = gas == null ? null : gas * fac;
    const g7 = (h.gas7 || []).map(x => x.v).filter(x => x != null);
    const g7d = h.gas7 || [], gy = g7d.length > 1 && g7d[g7d.length - 2].v != null ? g7d[g7d.length - 2].v * fac : null;
    const c = h.climate || {}, dhw = h.dhw || {};
    if (!ok(c.mode)) c.mode = null;
    if (!ok(c.preset)) c.preset = null;
    const burner = v.burner == null ? null : v.burner >= 1;
    const tiles = [
      v.boiler_temp != null ? tile("🔥", "Kessel", v.boiler_temp, "°C") : "",
      v.supply_temp != null ? tile("➡️", "Vorlauf", v.supply_temp, "°C") : "",
      (v.dhw_temp ?? dhw.current) != null ? tile("🚿", "Warmwasser" + (dhw.target ? " (Soll " + f1(dhw.target, 0) + ")" : ""), v.dhw_temp ?? dhw.current, "°C") : "",
      v.pressure != null ? tile("💧", "Anlagendruck (min " + f1(pl.warn) + ")", v.pressure, "bar", ps == "rot" ? "bad" : ps == "gelb" ? "warn" : "ok", 1) : "",
      v.outside_temp != null ? tile("🌡️", "außen (Fühler)", v.outside_temp, "°C", "ok", 1) : "",
      v.power_today != null ? tile("⚡", "Strom heute" + (h.power_yesterday != null ? " · gestern " + f1(h.power_yesterday, 2) : ""), v.power_today, u.power_today || "kWh", "ok", 2) : "",
    ].filter(Boolean).slice(0, 6).join("");
    const mode = [c.mode && "<b>" + esc(c.mode) + "</b>", c.preset && c.preset != c.mode && "Programm <b>" + esc(c.preset) + "</b>",
      c.target != null && "Raum-Soll <b>" + f1(c.target, 0) + " °C</b>",
      h.error_code === 0 && "Fehlercode <b>keiner</b>", burner != null && (burner ? "Brenner <b>an</b>" + (v.modulation != null ? " (" + f1(v.modulation, 0) + " %)" : "") : "Brenner aus")].filter(Boolean).join(" · ");
    const upd = h.updated ? new Date(h.updated).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" }) : null;
    return head(cls, txt) +
      errs.filter(e => ok(e.state)).map(e => `<div class="err">⛔ ${esc(e.name)}: ${esc(e.state)}</div>`).join("") +
      (ps == "rot" || ps == "gelb" ? `<div class="err" style="color:var(--${ps == "rot" ? "red" : "yellow"})">💧 Druck ${f1(v.pressure)} bar: Wasser nachfüllen bis ca. ${f1(pl.target)} bar</div>` : "") +
      `<div class="ht"><div class="gas"><b>${f1(gasKwh)}<small>kWh</small></b><span>Gas heute${fac != 1 && gas != null ? " · " + f1(gas, 2) + " m³" : ""}${gy != null ? " · gestern " + f1(gy, 0) + " kWh" : ""}</span></div>${gasChart(h.gas7, fac)}</div>
      ${tiles ? `<div class="hg">${tiles}</div>` : ""}
      ${mode ? `<div class="hl">${mode}</div>` : ""}
      <div class="foot">${off ? "⚠️ Viessmann-Cloud nicht erreichbar (Internet?): Werte fehlen, die Heizung läuft trotzdem. " : h.climate_na ? "Betriebsart gerade nicht abrufbar (Viessmann-Cloud antwortet nicht), die Heizung läuft trotzdem. " : ""}${upd ? "Stand " + upd : ""}</div>`;
  }

  function hintHtml() {
    const H = (S.hints && S.hints.hints) || [];
    return H.map(x => `<div>${esc(x.icon || "💡")} ${esc(x.text)}</div>`).join("");
  }

  function paint() {
    const el = document.getElementById("box-heat");
    if (el) { el.innerHTML = html(); el.hidden = false; }
    const hi = document.getElementById("box-hint");
    if (hi) { const t = hintHtml(); hi.innerHTML = t; hi.hidden = !t; }
  }

  async function load() {
    S.t = Date.now();
    try { S.heat = await api("heat") } catch (e) { S.heat = { status: "ha_error", error: String(e.message || e) } }
    if (Date.now() - S.th > 900000) { S.th = Date.now(); try { S.hints = await api("hints") } catch (e) { } }
    if (S.heat && S.heat.status == "ok") save();
    paint();
  }

  document.addEventListener("kp:render", ev => {
    if (ev.detail && ev.detail.view != "home") return;
    if (Date.now() - S.t > 60000) { if (!S.t && (S.heat)) paint(); load(); } else paint();
  });
  if (document.getElementById("box-heat")) document.dispatchEvent(new CustomEvent("kp:render", { detail: { view: "home" } }));
})();
