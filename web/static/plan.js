// Box "Heute-Plan" (Startseite, rechte Spalte): Schatten-Optimierer für einen dynamischen Tarif. Rein fiktiv.
// Daten: api("plan/today") (alle 15 min neu gerechnet), api("plan/year") (Jahres-Rückblick), api("latest") (Programm-SOC am WR).
(function () {
  const S = { plan: null, year: null, wr: null, t: 0, err: null };
  const css = `
#box-plan .pk{display:flex;gap:10px;margin:6px 0 8px}
#box-plan .pk>div{flex:1;background:color-mix(in srgb,var(--line) 35%,transparent);border-radius:8px;padding:6px 8px;min-width:0}
#box-plan .pk b{display:block;font-size:16px;color:var(--text)}
#box-plan .pk span{font-size:11.5px;color:var(--dim)}
#box-plan .pk .best b{color:var(--green)}
#box-plan svg{width:100%;height:auto;display:block;margin:2px 0 6px}
#box-plan .pb{display:grid;grid-template-columns:8px 1fr;gap:6px;margin:6px 0;font-size:13.5px;color:var(--text)}
#box-plan .pb i{border-radius:4px;margin-top:3px;height:calc(100% - 4px)}
#box-plan .pb small{display:block;color:var(--dim);font-size:12.5px;line-height:1.35}
#box-plan .pl{font-size:13px;color:var(--text);margin:6px 0}
#box-plan details{margin-top:6px;font-size:12.5px;color:var(--dim)}
#box-plan summary{cursor:pointer;color:var(--text);font-size:13px}
#box-plan details ul{margin:4px 0 0 16px;padding:0}
#box-plan table{width:100%;border-collapse:collapse;font-size:12px;margin-top:4px}
#box-plan td,#box-plan th{text-align:right;padding:2px 3px;border-bottom:1px solid var(--line)}
#box-plan td:first-child,#box-plan th:first-child{text-align:left}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);

  const COL = { charge_grid: "var(--grid)", hold: "var(--yellow)", reserve: "var(--red)", auto: "var(--bat)" };
  const hm = t => new Date(t * 1000).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  const e2 = v => v == null ? "–" : v.toLocaleString("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + " €";
  const n1 = v => v == null ? "–" : v.toLocaleString("de-DE", { maximumFractionDigits: 1 });

  function chart(p) {
    const s = p.series; if (!s || !s.length) return "";
    const W = 480, H = 96, n = s.length, bw = W / n;
    const pmax = Math.max(...s.map(x => x.buy)), pmin = Math.min(...s.map(x => x.buy));
    const pvmax = Math.max(0.05, ...s.map(x => Math.max(x.pv, x.load)));
    const lo = Math.floor(pmin) - 1, hi = Math.ceil(pmax) + 1;   // Achse wie bei Preis-Apps: von knapp unter Min bis über Max
    const y = v => H - 14 - (v - lo) / (hi - lo || 1) * (H - 30);
    let g = "";
    s.forEach((x, i) => {   // Preisbalken, Farbe nach Modus
      const col = COL[x.mode] || "var(--dim)", yy = y(x.buy);
      g += `<rect x="${(i * bw).toFixed(1)}" y="${yy.toFixed(1)}" width="${Math.max(bw - .3, .5).toFixed(1)}" height="${(H - 14 - yy).toFixed(1)}" fill="${col}" opacity="${x.mode == "auto" ? .28 : .75}"/>`;
    });
    const pv = s.map((x, i) => `${(i * bw + bw / 2).toFixed(1)},${(H - 14 - x.pv / pvmax * (H - 30)).toFixed(1)}`).join(" ");
    const soc = s.map((x, i) => `${(i * bw + bw / 2).toFixed(1)},${(H - 14 - x.soc / 100 * (H - 30)).toFixed(1)}`).join(" ");
    let ticks = "";
    s.forEach((x, i) => { const d = new Date(x.t * 1000); if (d.getMinutes() == 0 && d.getHours() % 6 == 0) ticks += `<text x="${(i * bw).toFixed(1)}" y="${H - 2}" font-size="9" fill="var(--dim)">${d.getHours() == 0 ? d.toLocaleDateString("de-DE", { weekday: "short" }) : d.getHours() + " h"}</text><line x1="${(i * bw).toFixed(1)}" x2="${(i * bw).toFixed(1)}" y1="6" y2="${H - 12}" stroke="var(--line)" stroke-width=".6"/>`; });
    return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Plan">${ticks}${g}
      <polyline points="${pv}" fill="none" stroke="var(--pv)" stroke-width="1.6"/>
      <polyline points="${soc}" fill="none" stroke="var(--bat)" stroke-width="2"/>
      <text x="2" y="9" font-size="9" fill="var(--dim)">Balken: Endpreis ${n1(pmin)}–${n1(pmax)} ct (Achse ab ${lo} ct) · <tspan fill="var(--bat)">Akku %</tspan> · <tspan fill="var(--pv)">PV-Prognose</tspan></text></svg>`;
  }

  function wrProgram() {   // aktuell gültiges Zeitfenster-SOC am WR (nur angezeigt)
    const L = S.wr; if (!L) return null;
    const now = new Date(), cur = now.getHours() * 100 + now.getMinutes();
    let best = null;
    for (let k = 1; k <= 6; k++) {
      const t = L["x_work_mode_program_" + k + "_time"], s = L["x_work_mode_program_" + k + "_soc"];
      if (!t || !s) continue;
      if (t.v <= cur && (!best || t.v > best.t)) best = { t: t.v, soc: s.v };
    }
    if (!best) { const s = L["x_work_mode_program_6_soc"]; return s ? s.v : null; }
    return best.soc;
  }

  function yearHtml() {
    const y = S.year; if (!y) return "";
    if (y.status == "running") return `<div class="pl small">Jahres-Rückblick wird gerechnet (ca. 10 min)…</div>`;
    if (y.status != "done") return `<div class="pl small">Jahres-Rückblick: ${esc(y.error || "noch nicht gerechnet")}</div>`;
    const T = y.total, rows = y.months.map(m => `<tr><td>${m.month.slice(5)}/${m.month.slice(2, 4)}</td><td>${n1(m.A_fixed)}</td><td>${n1(m.B_dyn)}</td><td>${n1(m.D_plan)}</td><td>${n1(m.E_perfect)}</td><td>${m.D_grid_charge_kwh}</td></tr>`).join("");
    const d = T.D_plan - T.A_fixed;
    return `<details><summary>Rückblick 12 Monate: dynamisch mit Plan <b>${e2(T.D_plan)}</b>, Festpreis <b>${e2(T.A_fixed)}</b> → ${d < 0 ? "dynamisch " + e2(-d) + " günstiger" : "Festpreis " + e2(d) + " günstiger"}</summary>
      <table><tr><th>Monat</th><th>Fest</th><th>dyn.</th><th>Plan</th><th>perfekt</th><th>Netzl. kWh</th></tr>${rows}
      <tr><th>Summe</th><th>${n1(T.A_fixed)}</th><th>${n1(T.B_dyn)}</th><th>${n1(T.D_plan)}</th><th>${n1(T.E_perfect)}</th><th></th></tr></table>
      <div>Einfache Preisgrenze (wie evcc): ${e2(T.C_limit)}. ${y.notes.map(esc).join(" · ")}</div></details>`;
  }

  function html() {
    const p = S.plan;
    if (!p) return `<h2>Heute-Plan <span class="muted small">dyn. Tarif, fiktiv</span></h2><div class="small">${S.err ? "Nicht verfügbar: " + esc(S.err) : "wird gerechnet…"}</div>`;
    const c = p.cost, best = Math.min(c.plan, c.dyn_auto, c.fixed);
    const blocks = p.blocks.filter(b => !(b.mode == "auto" && b.title == "Normalbetrieb"));
    const shown = blocks.slice(0, 5), more = blocks.slice(5);
    const blk = b => `<div class="pb"><i style="background:${COL[b.mode]}"></i><div><b>${esc(b.when)}</b> ${esc(b.title)}<small>${esc(b.why)}</small></div></div>`;
    const wr = wrProgram(), r = p.reserve;
    return `<h2>Heute-Plan <span class="muted small">dyn. Tarif 16321, fiktiv · bis ${new Date(p.until * 1000).toLocaleDateString("de-DE", { weekday: "short" })} 24 Uhr</span></h2>
      <div class="pk"><div class="${c.plan == best ? "best" : ""}"><span>mit Plan</span><b>${e2(c.plan)}</b></div>
        <div class="${c.dyn_auto == best ? "best" : ""}"><span>dyn. ohne Plan</span><b>${e2(c.dyn_auto)}</b></div>
        <div class="${c.fixed == best ? "best" : ""}"><span>Festpreis</span><b>${e2(c.fixed)}</b></div></div>
      ${p.soc_start > p.soc_now + 1 ? `<div class="small">Fiktiver Start bei ${n1(p.soc_start)} % (Reserve), echter Akku ${n1(p.soc_now)} %. Unter der Reserve dürfte nichts entladen werden.</div>` : ""}
      ${chart(p)}
      <div class="pl">☀️ PV heute noch ${n1(p.pv.today_rest_kwh)} kWh · morgen ${n1(p.pv.tomorrow_kwh)} kWh${p.pv.tomorrow_peak ? " (Spitze " + hm(p.pv.tomorrow_peak) + ")" : ""} · Verbrauch ca. ${n1(p.load.day_kwh)} kWh/Tag</div>
      ${shown.map(blk).join("")}
      ${more.length ? `<details><summary>${more.length} weitere Schritte</summary>${more.map(blk).join("")}</details>` : ""}
      <div class="pl">🛡️ Notstromreserve <b>${r.setting_pct} %</b> (Monatswert)${wr != null ? ` · am WR jetzt ${wr} %` : ""} · Empfehlung für 2 Tage Ausfall: <b>${r.recommended_pct} %</b><br><span class="small">${esc(r.why)}</span></div>
      ${p.calib ? `<div class="pl small">🔋 ${esc(p.calib.text)}</div>` : ""}
      <details><summary>Regeln und Schwellen</summary><ul>${p.rules.map(x => `<li>${esc(x)}</li>`).join("")}<li>Verbrauch: ${esc(p.load.source)}</li></ul><div>${esc(p.sources)} · Kosten jeweils mit gleich bewertetem Akkustand am Ende, inkl. Verschleiß.</div></details>
      ${yearHtml()}`;
  }

  function paint() {
    const el = document.getElementById("box-plan"); if (!el) return;
    const open = [...el.querySelectorAll("details")].map(d => d.open);
    el.innerHTML = html();
    el.querySelectorAll("details").forEach((d, i) => { if (open[i]) d.open = true; });
    el.hidden = false;
  }

  try { const c = JSON.parse(localStorage.getItem("kp_plan_v1") || "null"); if (c && Date.now() - c.t < 6 * 3600e3 && !S.plan) { S.plan = c.plan; S.wr = c.wr; S.year = c.year } } catch (e) { }

  async function load() {
    S.t = Date.now();
    try { S.plan = await api("plan/today"); S.err = null } catch (e) { S.err = String(e.message || e) }
    try { S.wr = await api("latest") } catch (e) { }
    try { S.year = await api("plan/year") } catch (e) { }
    if (S.plan && !S.err) try { localStorage.setItem("kp_plan_v1", JSON.stringify({ t: Date.now(), plan: S.plan, wr: S.wr, year: S.year })) } catch (e) { }
    paint();
  }

  document.addEventListener("kp:render", ev => {
    if (ev.detail && ev.detail.view != "home") return;
    if (Date.now() - S.t > 300000) { if (!S.t && (S.plan)) paint(); load(); } else paint();
  });
  setInterval(() => { if (document.getElementById("box-plan")) load(); }, 300000);
})();
// plan.js wird mit defer geladen: hat die Startseite schon gerendert, sofort laden
if (document.getElementById("box-plan")) document.dispatchEvent(new CustomEvent("kp:render", { detail: { view: "home" } }));
