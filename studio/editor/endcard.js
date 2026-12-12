// Editorul cartonașului de final („SEE YOU SOON”) din teaser. Fără dependențe, ES module.
// API: mountEditor(container, {background, card, onChange}) -> {getCard}; renderPNG(card) -> Promise<Blob>.
// O singură funcție de desen (draw) pentru previzualizare și export: ce vezi e exact ce iese în MP4.
export const FONTS = ["Arial Black", "Impact", "Helvetica", "Georgia"];
const W = 1080, H = 1920, LH = 1.12, M = 60;   // M = marginea sigură față de marginile video-ului
// TikTok/Reels pun peste video descrierea (jos) și butoanele (dreapta): acolo textul se pierde
const COVERED = [[0, 1560, W, H - 1560], [940, 820, W - 940, 740]];

function pad(el, size) { return el.bg ? size * 0.18 : 0; }

function wrap(ctx, el, size) {
  ctx.font = `${size}px "${el.font}"`;
  const max = el.w - 2 * pad(el, size), out = [];
  for (const para of String(el.text).split("\n")) {
    let line = "";
    for (const word of para.split(/\s+/).filter(Boolean)) {
      const t = line ? line + " " + word : word;
      if (line && ctx.measureText(t).width > max) { out.push(line); line = word; } else line = t;
    }
    out.push(line);
  }
  return out;
}

// textul se micșorează singur până încape în casetă (nu iese niciodată din ea)
function fit(ctx, el) {
  for (let size = el.size; ; size = Math.floor(size * 0.94)) {
    const lines = wrap(ctx, el, size), p = pad(el, size);
    const fits = lines.length * size * LH + 2 * p <= el.h + size * 0.15 && lines.every(l => ctx.measureText(l).width <= el.w - 2 * p);
    if (fits || size <= 12) return { size, lines, p };
  }
}

export function draw(ctx, card) {
  for (const el of card.elements) {
    ctx.save();
    ctx.translate(el.x + el.w / 2, el.y + el.h / 2);
    ctx.rotate((el.rotation || 0) * Math.PI / 180);
    ctx.translate(-el.w / 2, -el.h / 2);
    ctx.globalAlpha = el.opacity ?? 1;
    if (el.type === "box") {
      ctx.fillStyle = el.fill; ctx.fillRect(0, 0, el.w, el.h);
    } else {
      if (el.bg) { ctx.fillStyle = el.bg; ctx.fillRect(0, 0, el.w, el.h); }
      const { size, lines, p } = fit(ctx, el), lh = size * LH;
      ctx.fillStyle = el.color; ctx.textBaseline = "middle";
      ctx.textAlign = el.align || "left";
      const x = el.align === "center" ? el.w / 2 : el.align === "right" ? el.w - p : p;
      const y0 = el.h / 2 - (lines.length - 1) * lh / 2;
      lines.forEach((l, i) => ctx.fillText(l, x, y0 + i * lh));
    }
    ctx.restore();
  }
}

export async function renderPNG(card) {
  await document.fonts.ready;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  draw(c.getContext("2d"), card);
  return new Promise(res => c.toBlob(res, "image/png"));
}

// --- culori din copertă ---
const hex = (r, g, b) => "#" + [r, g, b].map(v => Math.round(v).toString(16).padStart(2, "0")).join("");
function hsl2rgb(h, s, l) {
  const k = n => (n + h / 30) % 12, a = s * Math.min(l, 1 - l);
  return [0, 8, 4].map(n => 255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1))));
}
export function contrast(c) {  // text negru sau alb pe culoarea c
  const [r, g, b] = [1, 3, 5].map(i => parseInt(c.slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55 ? "#111111" : "#ffffff";
}
export function palette(img) {
  const c = document.createElement("canvas"); c.width = 36; c.height = 64;
  const g = c.getContext("2d"); g.drawImage(img, 0, 0, 36, 64);
  const d = g.getImageData(0, 0, 36, 64).data;
  let best = [212, 178, 106], score = -1;
  for (let i = 0; i < d.length; i += 4) {
    const mx = Math.max(d[i], d[i + 1], d[i + 2]), mn = Math.min(d[i], d[i + 1], d[i + 2]);
    const sc = (mx ? (mx - mn) / mx : 0) * mx;   // culoarea cea mai vie, nu cea mai des întâlnită (fundalul e întunecat)
    if (sc > score) { score = sc; best = [d[i], d[i + 1], d[i + 2]]; }
  }
  const [r, gg, b] = best.map(v => v / 255), mx = Math.max(r, gg, b), mn = Math.min(r, gg, b), dl = mx - mn;
  const h = dl === 0 ? 45 : mx === r ? 60 * (((gg - b) / dl) % 6) : mx === gg ? 60 * ((b - r) / dl + 2) : 60 * ((r - gg) / dl + 4);
  const accent = hex(...hsl2rgb((h + 360) % 360, score < 30 ? 0.55 : 0.75, 0.6));   // coperta gri -> culoare discretă
  return { accent, on: contrast(accent) };
}

// --- șabloane: aceleași texte, altă așezare; totul în zona pe care TikTok/Reels nu o acoperă ---
const T = (id, x, y, w, h, size, o = {}) => ({ id, type: "text", x, y, w, h, rotation: 0, font: "Arial Black", size,
  color: "#ffffff", align: "left", bg: null, opacity: 1, ...o });
export const TEMPLATES = {
  banda: ["Bandă", p => [
    { id: "placa", type: "box", x: 0, y: 1150, w: W, h: 340, rotation: 0, fill: "#000000", opacity: 0.6 },
    T("titlu", M, 1170, 860, 150, 104), T("piesa", M, 1320, 860, 80, 52, { color: p.accent }),
    T("cta", M, 1405, 860, 60, 36, { opacity: 0.85 }),
    T("data", 690, 1040, 260, 110, 84, { rotation: 5, align: "center", bg: p.accent, color: p.on })]],
  centrat: ["Centrat", p => [
    T("titlu", 90, 640, 900, 320, 150, { align: "center" }), T("piesa", 90, 980, 900, 100, 60, { align: "center", color: p.accent }),
    T("data", 390, 1110, 300, 120, 84, { rotation: -4, align: "center", bg: p.accent, color: p.on }),
    T("cta", 90, 1270, 900, 64, 38, { align: "center", opacity: 0.85 })]],
  sticker: ["Stickere", p => [
    T("titlu", 80, 600, 920, 280, 130, { rotation: -3, align: "center", bg: p.accent, color: p.on }),
    T("piesa", 160, 920, 760, 110, 58, { rotation: 2, align: "center", bg: "#ffffff", color: "#111111" }),
    T("data", 560, 1080, 320, 120, 84, { rotation: 6, align: "center", bg: "#111111", color: p.accent }),
    T("cta", 140, 1260, 800, 64, 38, { align: "center" })]],
  minimal: ["Minimal", p => [
    T("titlu", M, 1240, 860, 100, 70), T("piesa", M, 1340, 860, 70, 44, { color: p.accent, font: "Helvetica" }),
    T("data", M, 1415, 860, 56, 38, { font: "Helvetica", opacity: 0.8 }), T("cta", M, 1475, 860, 50, 32, { font: "Helvetica", opacity: 0.7 })]],
};
const SLOTS = [["titlu", "Titlu mare"], ["piesa", "Numele piesei"], ["data", "Data lansării"], ["cta", "Îndemn (ex. PRE-SAVE ÎN BIO)"]];

export function applyTemplate(card, name, pal) {
  const text = id => card.elements.find(e => e.id === id)?.text ?? (id === "titlu" ? "SEE YOU SOON" : "");
  const els = TEMPLATES[name][1](pal).filter(e => e.type === "box" || String(text(e.id)).trim())
    .map(e => e.type === "box" ? e : { ...e, text: text(e.id) });
  const own = card.elements.filter(e => !SLOTS.some(s => s[0] === e.id) && e.id !== "placa");   // textele adăugate de mână rămân
  return { ...card, elements: [...els, ...own], styled: name, accent: pal.accent };
}

// --- editorul ---
const rot = (x, y, deg) => { const a = deg * Math.PI / 180; return [x * Math.cos(a) - y * Math.sin(a), x * Math.sin(a) + y * Math.cos(a)]; };
function local(el, px, py) {  // punct din cartonaș -> coordonate locale ale elementului (0..w, 0..h)
  const [x, y] = rot(px - (el.x + el.w / 2), py - (el.y + el.h / 2), -(el.rotation || 0));
  return [x + el.w / 2, y + el.h / 2];
}

export function mountEditor(container, { background, card, onChange = () => {} }) {
  card = structuredClone(card);
  container.innerHTML = `
    <div class="ec-wrap" style="display:flex;gap:18px;flex-wrap:wrap;align-items:flex-start">
      <canvas width="${W}" height="${H}" tabindex="0" aria-label="Cartonașul de final; trage elementele ca să le muți"
        style="height:min(70vh,640px);max-width:100%;aspect-ratio:9/16;touch-action:none;background:#111;cursor:default;outline-offset:3px"></canvas>
      <div style="flex:1;min-width:240px;display:grid;gap:14px;align-content:start">
        <div class="ec-top" style="display:grid;gap:10px"></div>
        <div class="ec-panel" style="display:grid;gap:10px;align-content:start;border-top:1px solid #333;padding-top:12px"></div>
      </div>
    </div>`;
  const cv = container.querySelector("canvas"), ctx = cv.getContext("2d");
  const panel = container.querySelector(".ec-panel"), top = container.querySelector(".ec-top");
  let sel = null, drag = null, showSafe = true, pal = { accent: card.accent || "#d4b26a", on: contrast(card.accent || "#d4b26a") };
  const past = [JSON.stringify(card)], future = [];
  const bg = new Image();
  bg.onload = () => {
    if (!card.accent) pal = palette(bg);
    if (!card.styled) {   // prima deschidere: aranjat automat, în culorile copertei
      card = applyTemplate(card, "banda", pal); past.length = 0; buildTop(); buildPanel(); commit();
    }
    paint();
  };
  bg.src = background;
  const k = () => W / cv.getBoundingClientRect().width;  // pixeli de cartonaș pe pixel de ecran
  const cur = () => card.elements.find(e => e.id === sel);
  function commit() {   // o stare nouă: istoric pentru Anulează + anunță pagina
    const s = JSON.stringify(card);
    if (s !== past[past.length - 1]) { past.push(s); if (past.length > 100) past.shift(); future.length = 0; }
    paint(); onChange(structuredClone(card));
  }
  function restore(s) { card = JSON.parse(s); if (card.accent) pal = { accent: card.accent, on: contrast(card.accent) }; if (!cur()) sel = null; buildTop(); buildPanel(); paint(); onChange(structuredClone(card)); }
  const undo = () => { if (past.length > 1) { future.push(past.pop()); restore(past[past.length - 1]); } };
  const redo = () => { if (future.length) { past.push(future.pop()); restore(past[past.length - 1]); } };

  function paint() {
    ctx.clearRect(0, 0, W, H);
    if (bg.complete && bg.naturalWidth) ctx.drawImage(bg, 0, 0, W, H);
    draw(ctx, card);
    const s = k();
    if (showSafe) {   // doar în editor, nu și în teaser
      ctx.save(); ctx.fillStyle = "rgba(255,60,60,.16)"; ctx.strokeStyle = "rgba(255,90,90,.7)"; ctx.lineWidth = 2 * s; ctx.setLineDash([10 * s, 8 * s]);
      for (const r of COVERED) { ctx.fillRect(...r); ctx.strokeRect(...r); }
      ctx.setLineDash([]); ctx.fillStyle = "rgba(255,150,150,.9)"; ctx.font = `${26 * s}px Helvetica`;
      ctx.fillText("acoperit de TikTok / Reels", 24, 1600 + 30 * s); ctx.restore();
    }
    if (drag?.guides) {
      ctx.save(); ctx.strokeStyle = "#ff4dd8"; ctx.lineWidth = 2 * s;
      for (const [x1, y1, x2, y2] of drag.guides) { ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke(); }
      ctx.restore();
    }
    const el = cur();
    if (!el) return;
    ctx.save();
    ctx.translate(el.x + el.w / 2, el.y + el.h / 2); ctx.rotate((el.rotation || 0) * Math.PI / 180); ctx.translate(-el.w / 2, -el.h / 2);
    ctx.strokeStyle = "#4da3ff"; ctx.lineWidth = 2 * s; ctx.setLineDash([8 * s, 6 * s]);
    ctx.strokeRect(0, 0, el.w, el.h); ctx.setLineDash([]);
    ctx.beginPath(); ctx.moveTo(el.w / 2, 0); ctx.lineTo(el.w / 2, -30 * s); ctx.stroke();
    ctx.fillStyle = "#4da3ff";
    for (const [x, y] of [[el.w, el.h], [el.w / 2, -30 * s]]) { ctx.beginPath(); ctx.arc(x, y, 9 * s, 0, 7); ctx.fill(); }
    ctx.restore();
  }

  function point(e) { const r = cv.getBoundingClientRect(); return [(e.clientX - r.left) * W / r.width, (e.clientY - r.top) * H / r.height]; }

  // lipește elementul de centru, de marginile sigure și de alte elemente când ajunge aproape; întoarce ghidajele
  function snap(el) {
    const t = 14 * k(), g = [], cx = el.x + el.w / 2, cy = el.y + el.h / 2;
    if (Math.abs(cx - W / 2) < t) { el.x = Math.round(W / 2 - el.w / 2); g.push([W / 2, 0, W / 2, H]); }
    else if (Math.abs(el.x - M) < t) { el.x = M; g.push([M, 0, M, H]); }
    else if (Math.abs(el.x + el.w - (W - M)) < t) { el.x = W - M - el.w; g.push([W - M, 0, W - M, H]); }
    else {
      const o = card.elements.find(o => o.id !== el.id && Math.abs(el.x - o.x) < t);   // aliniat la stânga cu alt element
      if (o) { el.x = o.x; g.push([o.x, 0, o.x, H]); }
    }
    if (Math.abs(cy - H / 2) < t) { el.y = Math.round(H / 2 - el.h / 2); g.push([0, H / 2, W, H / 2]); }
    return g;
  }

  cv.addEventListener("pointerdown", e => {
    const [px, py] = point(e), s = k(), el = cur();
    if (el) {
      const [lx, ly] = local(el, px, py), near = (x, y) => Math.hypot(lx - x, ly - y) < 22 * s;
      if (near(el.w, el.h)) drag = { mode: "size", el: { ...el } };
      else if (near(el.w / 2, -30 * s)) drag = { mode: "rot" };
    }
    if (!drag) {
      const hit = [...card.elements].reverse().find(el => { const [x, y] = local(el, px, py); return x >= 0 && y >= 0 && x <= el.w && y <= el.h; });
      sel = hit ? hit.id : null;
      if (hit) drag = { mode: "move", dx: px - hit.x, dy: py - hit.y };
      buildPanel();
    }
    if (drag) cv.setPointerCapture(e.pointerId);
    cv.focus(); paint();
  });
  cv.addEventListener("pointermove", e => {
    const el = cur();
    if (!drag || !el) return;
    const [px, py] = point(e);
    if (drag.mode === "move") { el.x = Math.round(px - drag.dx); el.y = Math.round(py - drag.dy); drag.guides = e.altKey ? [] : snap(el); }
    else if (drag.mode === "rot") {
      let a = Math.atan2(py - (el.y + el.h / 2), px - (el.x + el.w / 2)) * 180 / Math.PI + 90;
      a = ((a + 540) % 360) - 180;
      el.rotation = Math.abs(a) < 3 ? 0 : Math.round(a);
    } else {  // redimensionare cu colțul din stânga-sus fix, și când elementul e rotit
      const o = drag.el, [lx, ly] = local(o, px, py), w = Math.max(40, lx), h = Math.max(30, ly);
      const [tx, ty] = rot(-o.w / 2, -o.h / 2, o.rotation || 0), [nx, ny] = rot(w / 2, h / 2, o.rotation || 0);
      const cx = o.x + o.w / 2 + tx + nx, cy = o.y + o.h / 2 + ty + ny;
      Object.assign(el, { w: Math.round(w), h: Math.round(h), x: Math.round(cx - w / 2), y: Math.round(cy - h / 2) });
    }
    paint();
  });
  const end = () => { if (drag) { drag = null; commit(); buildPanel(); } };
  cv.addEventListener("pointerup", end);
  cv.addEventListener("pointercancel", end);
  cv.addEventListener("keydown", e => {
    const el = cur();
    if (!el || e.target !== cv || e.ctrlKey || e.metaKey) return;
    const step = e.shiftKey ? 10 : 1, mv = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
    if (mv) { e.preventDefault(); el.x += mv[0]; el.y += mv[1]; commit(); }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); remove(); }
  });
  container.addEventListener("keydown", e => {
    if (!(e.ctrlKey || e.metaKey) || ["INPUT", "TEXTAREA"].includes(e.target.tagName)) return;
    const key = e.key.toLowerCase();
    if (key === "z" && !e.shiftKey) { e.preventDefault(); undo(); }
    else if (key === "y" || (key === "z" && e.shiftKey)) { e.preventDefault(); redo(); }
    else if (key === "d") { e.preventDefault(); duplicate(); }
  });

  function remove() { card.elements = card.elements.filter(e => e.id !== sel); sel = null; buildTop(); buildPanel(); commit(); }
  function duplicate() {
    const el = cur();
    if (!el) return;
    const id = el.type + Date.now();
    card.elements.push({ ...structuredClone(el), id, x: el.x + 30, y: el.y + 30 });
    sel = id; buildPanel(); commit();
  }

  const st = "height:38px;padding:0 10px;border:0;background:#262626;color:#eee;font:inherit;width:100%";
  const small = "height:34px;padding:0 12px";
  function field(label, input) { return `<label style="display:grid;gap:4px;margin:0">${label}${input}</label>`; }

  // partea de sus: șablon, texte rapide, culoare, Anulează; merge fără să selectezi nimic pe cartonaș
  function buildTop() {
    top.innerHTML = `<div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center"><span style="opacity:.7">Șablon</span>
        ${Object.entries(TEMPLATES).map(([id, [n]]) => `<button type="button" class="btn ${card.styled === id ? "" : "quiet"}" data-t="${id}" style="${small}">${n}</button>`).join("")}</div>
      ${SLOTS.map(([id, label]) => field(label, `<input data-slot="${id}" style="${st}" autocomplete="off">`)).join("")}
      <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center">
        <label style="display:flex;gap:8px;align-items:center;margin:0">Culoare accent <input type="color" data-a="accent" value="${pal.accent}" style="width:44px;height:32px;padding:0;border:0;margin:0"></label>
        <button type="button" class="btn quiet" data-a="auto" style="${small}" title="Ia din nou culoarea din copertă">Din copertă</button>
        <button type="button" class="btn quiet" data-a="undo" style="${small}" title="Ctrl+Z">↶ Anulează</button>
        <button type="button" class="btn quiet" data-a="redo" style="${small}" title="Ctrl+Y">↷ Refă</button>
        <label style="display:flex;gap:6px;align-items:center;margin:0"><input type="checkbox" data-a="safe" ${showSafe ? "checked" : ""} style="width:auto;height:auto;margin:0"> Zone acoperite de TikTok</label>
      </div>`;
    top.querySelectorAll("[data-slot]").forEach(inp => {
      inp.value = card.elements.find(e => e.id === inp.dataset.slot)?.text ?? "";
      inp.addEventListener("input", () => {
        const id = inp.dataset.slot, v = inp.value, el = card.elements.find(e => e.id === id);
        if (el && v.trim()) el.text = v;
        else if (el) { card.elements = card.elements.filter(e => e.id !== id); if (sel === id) sel = null; }   // gol = scos de pe cartonaș
        else if (v.trim()) {   // nu exista: îl pun unde îl așază șablonul curent
          const slot = TEMPLATES[card.styled || "banda"][1](pal).find(e => e.id === id);
          if (slot) card.elements.push({ ...slot, text: v });
        }
        buildPanel(); commit();
      });
    });
    top.querySelectorAll("[data-t]").forEach(b => b.onclick = () => { card = applyTemplate(card, b.dataset.t, pal); sel = null; buildTop(); buildPanel(); commit(); });
    const recolor = next => {   // tot ce avea vechiul accent primește noul accent
      const old = pal.accent;
      pal = next;
      for (const e of card.elements) {
        if (e.color === old) e.color = pal.accent;
        if (e.bg === old) { e.bg = pal.accent; if (e.color === contrast(old)) e.color = pal.on; }
      }
      card.accent = pal.accent; buildTop(); buildPanel(); commit();
    };
    top.querySelector("[data-a=accent]").addEventListener("change", e => recolor({ accent: e.target.value, on: contrast(e.target.value) }));
    top.querySelector("[data-a=auto]").onclick = () => { if (bg.naturalWidth) recolor(palette(bg)); };
    top.querySelector("[data-a=undo]").onclick = undo;
    top.querySelector("[data-a=redo]").onclick = redo;
    top.querySelector("[data-a=safe]").onchange = e => { showSafe = e.target.checked; paint(); };
  }

  function buildPanel() {
    const el = cur();
    let html = `<div style="display:flex;gap:8px;flex-wrap:wrap"><button type="button" data-a="add" class="btn">+ Text</button>
      <button type="button" data-a="dup" class="btn quiet" ${el ? "" : "disabled"} title="Ctrl+D">Duplică</button>
      <button type="button" data-a="del" class="btn quiet" ${el ? "" : "disabled"}>Șterge</button></div>`;
    if (!el) html += `<p style="margin:0;opacity:.7">Apasă pe un element ca să-l editezi. Trage de el ca să-l muți (se lipește de centru și de margini; ține Alt ca să nu se lipească), de colțul din dreapta-jos ca să-l redimensionezi și de punctul de sus ca să-l rotești. Textul se micșorează singur ca să încapă.</p>`;
    else if (el.type === "box")
      html += field("Culoare", `<input type="color" data-k="fill" value="${el.fill}">`)
        + field("Opacitate", `<input type="range" min="0" max="1" step="0.05" data-k="opacity" value="${el.opacity ?? 1}">`);
    else
      html += field("Text", `<textarea data-k="text" rows="3" style="${st};height:auto;padding:8px 10px"></textarea>`)
        + field("Font", `<select data-k="font" style="${st}">${FONTS.map(f => `<option ${f === el.font ? "selected" : ""}>${f}</option>`).join("")}</select>`)
        + field("Mărime maximă", `<input type="number" min="10" max="400" data-k="size" value="${el.size}" style="${st}">`)
        + field("Aliniere", `<select data-k="align" style="${st}">${[["left", "stânga"], ["center", "centru"], ["right", "dreapta"]].map(([v, t]) => `<option value="${v}" ${v === (el.align || "left") ? "selected" : ""}>${t}</option>`).join("")}</select>`)
        + field("Culoare text", `<input type="color" data-k="color" value="${el.color}">`)
        + `<label style="display:flex;gap:8px;align-items:center;margin:0"><input type="checkbox" data-k="hasbg" ${el.bg ? "checked" : ""} style="width:auto;height:auto;margin:0"> Fundal (sticker)</label>`
        + (el.bg ? field("Culoare fundal", `<input type="color" data-k="bg" value="${el.bg}">`) : "")
        + field("Opacitate", `<input type="range" min="0" max="1" step="0.05" data-k="opacity" value="${el.opacity ?? 1}">`);
    panel.innerHTML = html;
    const ta = panel.querySelector("textarea");
    if (ta) ta.value = el.text;
    panel.querySelector("[data-a=add]").onclick = () => {
      const id = "text" + Date.now();
      card.elements.push({ id, type: "text", x: 140, y: 700, w: 800, h: 160, rotation: 0, text: "TEXT NOU", font: "Arial Black",
                           size: 100, color: "#ffffff", align: "center", bg: null });
      sel = id; buildPanel(); commit();
    };
    panel.querySelector("[data-a=dup]").onclick = duplicate;
    panel.querySelector("[data-a=del]").onclick = remove;
    panel.querySelectorAll("[data-k]").forEach(inp => inp.addEventListener("input", () => {
      const e = cur(), key = inp.dataset.k;
      if (key === "hasbg") { e.bg = inp.checked ? pal.accent : null; if (inp.checked) e.color = pal.on; buildPanel(); }
      else e[key] = ["size", "opacity"].includes(key) ? +inp.value : inp.value;
      if (key === "text") { const q = top.querySelector(`[data-slot="${e.id}"]`); if (q) q.value = e.text; }
      commit();
    }));
  }
  buildTop(); buildPanel(); paint();
  document.fonts.ready.then(paint);
  addEventListener("resize", paint);
  return { getCard: () => structuredClone(card) };
}
