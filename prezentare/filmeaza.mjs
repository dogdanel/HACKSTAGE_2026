// Filmeaza panoul Amprenta intr-un Edge fara fereastra, prin DevTools (screencast), cadru cu cadru.
// Uz: node filmeaza.mjs [scena...]   -> prezentare/filmare/NN.mp4
// Cere panoul pornit (python amprenta/monitor.py) pe http://127.0.0.1:8040.
import { spawn, execFileSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync, existsSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const HERE = dirname(fileURLToPath(import.meta.url));
const OUT = join(HERE, "filmare");
const URL0 = "http://127.0.0.1:8040/";
const W = 1920, H = 1080, PORT = 9333, ZOOM = 1.5;   // pagina la 1280x720, randata la 1080p: text mai mare
const BROWSER = ["C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
                 "C:/Program Files/Google/Chrome/Application/chrome.exe"].find(existsSync);
const sleep = ms => new Promise(r => setTimeout(r, ms));

// Fiecare scena: pasi { js: "cod in pagina" } sau { wait: ms }. Scroll lin cu behavior: "smooth".
const go = sel => `document.querySelector(${JSON.stringify(sel)}).scrollIntoView({behavior:"smooth",block:"start"})`;
const openSong = id => `document.querySelector('.tile[data-id="${id}"]').click()`;
const panelTo = sel => `document.querySelector(${JSON.stringify(sel)}).scrollIntoView({behavior:"smooth",block:"center"})`;
const CARD = n => `file:///${join(HERE, "cadre.html").replaceAll("\\", "/")}#${n}`;
const GO = `document.body.classList.add("go")`;
const SCENES = {
  "00": { url: CARD("titlu"), steps: [{ wait: 600 }, { js: GO }, { wait: 6000 }] },
  "07": { url: CARD("fanpulse"), steps: [{ wait: 600 }, { js: GO }, { wait: 14000 }] },
  "08": { url: CARD("final"), steps: [{ wait: 600 }, { js: GO }, { wait: 10000 }] },
  // prezentarea v2 (2 minute)
  "v2-titlu": { url: CARD("titlu"), steps: [{ wait: 600 }, { js: GO }, { wait: 5000 }] },
  "v2-arh": { url: CARD("arhitectura"), steps: [{ wait: 600 }, { js: GO }, { wait: 22000 }] },
  "v2-scan": { url: CARD("scanare"), steps: [{ wait: 600 }, { js: GO }, { wait: 12000 }] },
  "v2-dif": { url: CARD("diferit"), steps: [{ wait: 600 }, { js: GO }, { wait: 9000 }] },
  "v2-final": { url: CARD("final"), steps: [{ wait: 600 }, { js: GO }, { wait: 8000 }] },
  "v2-fp": { url: CARD("fanpulse"), steps: [{ wait: 600 }, { js: GO }, { wait: 8000 }] },
  "v2-panou": [{ wait: 2500 }, { js: go("#h-gen") }, { wait: 3500 }, { js: go("#feed") }, { wait: 4000 }, { js: "window.scrollTo({top:0,behavior:'smooth'})" }, { wait: 2000 }],
  "v2-amprenta": [{ js: "location.hash='#piese'" }, { wait: 2000 }, { js: openSong(3) }, { wait: 2500 }, { js: panelTo("#p-img") }, { wait: 6000 },
                  { js: panelTo("#p-map") }, { wait: 5000 }],
  "v2-live": [{ js: "location.hash='#posturi'" }, { wait: 1500 }, { js: `document.querySelector('#filters button[data-f="live"]').click()` }, { wait: 4000 },
              { js: `location.href='/api/fisa?loc=Romexpo&from='+(Math.floor(Date.now()/1000)-86400)+'&to='+Math.ceil(Date.now()/1000)` }, { wait: 6000 }],
  "v2-studio": [{ js: "location.hash='#studio'" }, { wait: 3000 }, { js: "window.scrollBy({top:500,behavior:'smooth'})" }, { wait: 4000 }],
  "01": [{ wait: 2500 }, { js: go("#songs") }, { wait: 3000 }, { js: go("#feed") }, { wait: 3500 }, { js: "window.scrollTo({top:0,behavior:'smooth'})" }, { wait: 3000 }],
  "04": [{ wait: 1500 }, { js: go("#feed") }, { wait: 4000 }, { js: go("#songs") }, { wait: 2000 }, { js: openSong(4) }, { wait: 3500 },
         { js: panelTo("#p-chart") }, { wait: 3500 }, { js: panelTo("#p-map") }, { wait: 5000 }, { js: panelTo("#p-ranks") }, { wait: 3000 },
         { js: panelTo("#p-exp-sum") }, { wait: 2500 }],
  "05": [{ js: go("#songs") }, { wait: 1500 }, { js: openSong(4) }, { wait: 2000 }, { js: panelTo("#p-img") }, { wait: 9000 }],
  "06": [{ js: go("#stations") }, { wait: 1500 }, { js: `document.querySelector('#filters button[data-f="live"]').click()` }, { wait: 3500 },
         { js: go("#songs") }, { wait: 1500 }, { js: openSong(19) }, { wait: 2500 }, { js: panelTo("#p-map") }, { wait: 6000 }],
};

async function cdp() {
  for (let i = 0; i < 50; i++) {
    try {
      const tabs = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
      const page = tabs.find(t => t.type === "page");
      if (page) return page.webSocketDebuggerUrl;
    } catch {}
    await sleep(200);
  }
  throw new Error("browserul nu raspunde pe portul DevTools");
}

async function film(name, scene, ws, send, frames) {
  const steps = scene.steps ?? scene, url = scene.url ?? URL0;
  const dir = join(OUT, "cadre-" + name);
  rmSync(dir, { recursive: true, force: true }); mkdirSync(dir, { recursive: true });
  await send("Page.navigate", { url: "about:blank" }); await send("Page.navigate", { url }); await sleep(url === URL0 ? 6000 : 1500);   // panoul isi incarca datele (/api/state la 3 s)
  frames.length = 0; frames.dir = dir;
  await send("Page.startScreencast", { format: "jpeg", quality: 90, maxWidth: W, maxHeight: H, everyNthFrame: 1 });
  for (const s of steps) {
    if (s.wait) await sleep(s.wait);
    if (s.js) await send("Runtime.evaluate", { expression: s.js });
  }
  const end = Date.now() / 1000;   // ecranul static nu trimite cadre: ultimul cadru tine pana la oprire
  await send("Page.stopScreencast"); await sleep(300);
  // ecranul trimite cadre doar cand se schimba ceva: fiecare cadru tine pana la urmatorul (durata variabila -> 30 fps)
  const list = frames.map((f, i) => `file '${f.file}'\nduration ${((frames[i + 1]?.t ?? Math.max(end, f.t + 0.1)) - f.t).toFixed(3)}`).join("\n")
    + `\nfile '${frames.at(-1).file}'\n`;
  writeFileSync(join(dir, "list.txt"), list);
  const mp4 = join(OUT, name + ".mp4");
  execFileSync("ffmpeg", ["-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", join(dir, "list.txt"),
    "-vf", `scale=${W}:${H}:force_original_aspect_ratio=decrease,pad=${W}:${H}:(ow-iw)/2:(oh-ih)/2,fps=30,format=yuv420p`,
    "-c:v", "libx264", "-crf", "18", mp4]);
  console.log(name, frames.length, "cadre ->", mp4);
}

const want = process.argv.slice(2).length ? process.argv.slice(2) : Object.keys(SCENES);
mkdirSync(OUT, { recursive: true });
const prof = join(OUT, ".profil");
const br = spawn(BROWSER, ["--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${prof}`,
  `--window-size=${W / ZOOM},${H / ZOOM}`, "--hide-scrollbars", "--force-device-scale-factor=1", "--no-first-run", "--lang=ro-RO", "about:blank"], { stdio: "ignore" });
try {
  const ws = new WebSocket(await cdp());
  await new Promise(r => ws.onopen = r);
  let id = 0; const pending = new Map(); const frames = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && pending.has(m.id)) { pending.get(m.id)(m.result); pending.delete(m.id); }
    if (m.method === "Page.screencastFrame") {
      const file = join(frames.dir, String(frames.length).padStart(5, "0") + ".jpg").replaceAll("\\", "/");
      writeFileSync(file, Buffer.from(m.params.data, "base64"));
      frames.push({ file, t: Date.now() / 1000 });   // ceasul nostru, acelasi cu cel de la oprire
      ws.send(JSON.stringify({ id: ++id, method: "Page.screencastFrameAck", params: { sessionId: m.params.sessionId } }));
    }
  };
  const send = (method, params = {}) => new Promise(r => { const i = ++id; pending.set(i, r); ws.send(JSON.stringify({ id: i, method, params })); });
  await send("Emulation.setDeviceMetricsOverride", { width: W / ZOOM, height: H / ZOOM, deviceScaleFactor: ZOOM, mobile: false });
  for (const n of want) await film(n, SCENES[n], ws, send, frames);
  ws.close();
} finally { br.kill(); }
