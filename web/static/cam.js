// Box "Kamera" auf der Startseite: Standbild alle 10 s (api camera/snap), Klick = Livebild (go2rtc, MSE über WebSocket).
// Ohne aspect-ratio/inset, damit auch ältere Browser (Tablet, älteres iOS) das Bild zeigen.
// Livebild läuft nur, solange die Großansicht offen ist; beim Schließen wird die Verbindung getrennt.
(function () {
  const EVERY = 10000, S = { t: 0, ok: null, timer: 0, busy: false, info: null };
  const CAMICON = '<svg class="cic" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 7h3l2-3h6l2 3h3a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="4"/></svg>';   // eigenes Symbol statt Emoji: überall gleich groß, auch am TV
  const css = `
#box-cam{padding:0;overflow:hidden;cursor:pointer}
#box-cam h2{padding:11px 13px 8px;margin:0}
.cic{vertical-align:-3px;margin-right:6px}
#box-cam .ci{position:relative;min-height:140px;background:#0b0f14}
#box-cam img{display:block;width:100%;height:auto}
#box-cam .ct{position:absolute;left:8px;bottom:8px;font-size:11.5px;color:#fff;background:rgba(0,0,0,.45);padding:2px 7px;border-radius:6px;font-variant-numeric:tabular-nums}
#box-cam .cl{position:absolute;right:8px;top:8px;font-size:12px;font-weight:650;color:#fff;background:rgba(0,0,0,.45);padding:3px 9px;border-radius:6px}
#box-cam .ce{position:absolute;top:0;left:0;right:0;bottom:0;display:flex;align-items:center;justify-content:center;text-align:center;padding:16px;color:var(--dim);font-size:13.5px}
#cam-live{position:fixed;top:0;left:0;right:0;bottom:0;z-index:999;background:rgba(0,0,0,.92);display:flex;flex-direction:column}
#cam-live .bar{display:flex;align-items:center;gap:10px;padding:10px 14px;color:#fff;font-size:14px}
#cam-live .bar b{flex:1;font-weight:650}
#cam-live .bar button{background:rgba(255,255,255,.14);color:#fff;border:0;border-radius:8px;padding:7px 13px;font-size:14px;cursor:pointer}
#cam-live .st{flex:1;min-height:0;display:flex;align-items:center;justify-content:center;position:relative}
#cam-live video-stream,#cam-live video,#cam-live img{width:100%;height:100%;object-fit:contain;display:block}
#cam-live .msg{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);color:#ccc;font-size:14px}`;
  const st = document.createElement("style"); st.textContent = css; document.head.appendChild(st);
  const hm = t => new Date(t).toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

  function box() { return document.getElementById("box-cam") }

  function paint() {
    const el = box(); if (!el) return;
    if (!el.dataset.ready) {
      el.dataset.ready = 1; el.hidden = false; el.onclick = openLive;
      el.innerHTML = `<h2><span>${CAMICON}Carport</span> <span class="go">Live ›</span></h2><div class="ci"><img alt="Kamerabild"><span class="ct"></span><div class="ce" hidden></div></div>`;
      if (S.url) el.querySelector("img").src = S.url;
    }
    el.querySelector(".ct").textContent = S.t ? "Stand " + hm(S.t) : "lädt …";
    const ce = el.querySelector(".ce");
    if (S.ok === false) { ce.hidden = false; ce.textContent = S.err || "Kamera nicht erreichbar"; } else ce.hidden = true;
  }

  // Bild direkt per URL laden (kein fetch/Blob: der Browser des LG-Fernsehers zeigt Blob-Bilder nicht an).
  // Erst im Hintergrund prüfen: ein kaputtes/leeres Bild (z. B. Kamera fährt hoch) ersetzt nicht das letzte gute.
  async function refresh() {
    const el = box(); if (!el || S.busy || (document.hidden && S.t) || document.getElementById("cam-live")) return;
    S.busy = true;
    const url = "api/camera/snap?t=" + Date.now();
    const ok = await new Promise(res => {
      const p = new Image(), to = setTimeout(() => res(false), 15000);
      p.onload = () => { clearTimeout(to); res(p.naturalWidth > 0) };
      p.onerror = () => { clearTimeout(to); res(false) };
      p.src = url;
    });
    if (ok) { S.url = url; const img = (box() || el).querySelector("img"); if (img) img.src = url; S.t = Date.now(); S.ok = true }
    else { S.ok = false; S.err = "Kamera gerade nicht erreichbar" }
    S.busy = false; paint();
  }

  function schedule() { clearInterval(S.timer); S.timer = setInterval(refresh, EVERY) }

  let modLoaded = null;
  function loadPlayer() {
    if (!modLoaded) modLoaded = import("/cam/video-stream.js").then(() => true, () => false);
    return modLoaded;
  }

  async function openLive() {
    if (document.getElementById("cam-live")) return;
    const ov = document.createElement("div"); ov.id = "cam-live";
    ov.innerHTML = `<div class="bar"><b>${CAMICON}Carport · Live</b><button data-x>Schließen ✕</button></div><div class="st"><div class="msg">Verbinde …</div></div>`;
    document.body.appendChild(ov);
    const stage = ov.querySelector(".st"), msg = ov.querySelector(".msg");
    const close = () => { ov.remove(); document.removeEventListener("keydown", esc); refresh() };
    const esc = e => { if (e.key == "Escape") close() };
    ov.querySelector("[data-x]").onclick = close; document.addEventListener("keydown", esc);
    if (!(await loadPlayer()) || !document.body.contains(ov)) { if (document.body.contains(ov)) fallback(stage, msg, ov); return }
    const v = document.createElement("video-stream");
    v.mode = "mse"; v.background = false;
    v.src = (location.protocol == "https:" ? "wss://" : "ws://") + location.host + "/cam/api/ws?src=kamera";
    stage.appendChild(v);
    // Läuft nach 10 s noch kein Bild: auf schnelle Standbilder umschalten
    setTimeout(() => {
      const vid = v.querySelector("video");
      if (document.body.contains(ov) && !(vid && vid.readyState >= 2)) { v.remove(); fallback(stage, msg, ov) }
      else msg.remove();
    }, 10000);
    v.addEventListener("playing", () => msg.remove(), true);
  }

  function fallback(stage, msg, ov) {
    msg.textContent = "Livebild nicht verfügbar – Standbild jede Sekunde";
    const img = document.createElement("img"); stage.appendChild(img);
    const tick = () => { if (!document.body.contains(ov)) return; const p = new Image();
      p.onload = () => { img.src = p.src; msg.remove(); setTimeout(tick, 1000) }; p.onerror = () => setTimeout(tick, 3000);
      p.src = "api/camera/snap?t=" + Date.now() };
    tick();
  }

  document.addEventListener("kp:render", ev => {
    if (ev.detail && ev.detail.view != "home") return;
    paint(); if (Date.now() - S.t > EVERY) refresh();
  });
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh() });
  schedule();
  if (box()) { paint(); refresh() }
})();
