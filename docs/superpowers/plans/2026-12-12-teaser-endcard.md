# Teaser + cartonaș de final editabil — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Studio scoate un teaser 9:16 (hook peste copertă + 3 s de cartonaș), iar un editor JS în browser permite editarea liberă a cartonașului și exportul lui ca PNG, pe care Python îl lipește în `teaser.mp4`.

**Architecture:** `studio/teaser.py` face baza video (ffmpeg) și exportul final (overlay PNG). `studio/editor/card.js` conține logica pură (desen, rupere text, hit-test, transformări), folosită identic la previzualizare și la export; `studio/editor/endcard.js` e UI-ul (canvas + pointer events + panou). Integrarea în site rămâne altcuiva, documentată în `studio/editor/README.md`.

**Tech Stack:** Python 3 + Pillow + ffmpeg prin `imageio_ffmpeg` (deja în `requirements.txt`); JS vanilla ES modules, fără dependențe; teste JS cu `node --test` (Node 22).

**Spec:** `docs/superpowers/specs/2026-12-12-teaser-endcard-design.md`

## Global Constraints
- Nu se modifică detectorul de hook (`hook.py`), `download.py`, nici restul ieșirilor Studio; în `run.py` doar se adaugă.
- Ieșire video 1080×1920, 30 fps, encodare cu `ENCODE` din `canvas.py`, audio AAC 192k.
- Cartonaș: `CARD_SEC = 3.0`, tranziție `0.5` s, fade-out audio pe cartonaș.
- Fără copertă: `run.py` printează `! lipsește cover: sar peste ... teaser` (prin lista existentă din `find_inputs`) și nu face teaser.
- Schema `endcard.json` exact ca în spec (`version: 1`, `width: 1080`, `height: 1920`, elemente `box` / `text` cu `bg` opțional).
- Fonturi editor: `["Arial Black", "Impact", "Helvetica", "Georgia"]`. Fără grafică/nume Beach, Please!.
- Texte UI și mesaje de eroare în română; comentarii scurte, ca în restul Studio.

## Review Focus
- **Piesa se termină imediat după hook** (hook la final): audio-ul de pe cartonaș trebuie umplut cu liniște, nu să scurteze clipul → test în Task 1.
- **Copertă ne-pătrată sau mică (800×800, 1280×720)**: baza iese tot 1080×1920, fără bare → test în Task 1 cu 1280×720.
- **PNG greșit la export** (altă mărime, fără canal alfa, fișier care nu e imagine): `ValueError` cu mesaj clar, nimic scris → test în Task 1.
- **Text lung / cuvânt foarte lung** în editor: se rupe pe rânduri în lățimea cutiei, iar un cuvânt mai lung decât cutia se rupe forțat → test `wrapLines` în Task 2.
- **Element rotit**: click pe colțul vizibil rotit selectează elementul, iar click în afara lui nu → test `hitTest` în Task 2.

---

### Task 1: `teaser.py` — baza teaser-ului și exportul

**Files:**
- Create: `studio/teaser.py`
- Create: `studio/test_teaser.py`
- Modify: `studio/run.py` (apel + `--data`), `studio/test_studio.py` (lista de fișiere așteptate)

**Interfaces:**
- Consumes: `ffmpeg`, `ENCODE` din `canvas.py`; `hook` dict din `cut_hooks` (`start`, `length`).
- Produces:
  - `CARD_SEC: float = 3.0`, `XFADE: float = 0.5`
  - `default_card(title: str, date: str | None) -> dict` (schema din spec; fără `date` lipsește elementul `data`)
  - `make_teaser_base(cover: Path, song: Path, hook_wav: Path, hook_start: float, out_dir: Path, title: str, date: str | None = None) -> None` → scrie `teaser_base.mp4`, `endcard_bg.jpg`, `endcard.json`
  - `export_teaser(out_dir: Path, card_png: Path, dst: Path | None = None) -> Path` (implicit `out_dir / "teaser.mp4"`)
  - CLI: `python teaser.py <folder_piesă> <card.png>`

- [ ] **Step 1: Write the failing test** `studio/test_teaser.py` (script cu `main()`, ca `test_studio.py`; refolosește `synth_song` din `test_studio`):

```python
def main():
    with tempfile.TemporaryDirectory() as d:
        d = Path(d); song = d / "piesa.wav"; synth_song(song)
        Image.new("RGB", (1280, 720), "tomato").save(d / "cover.jpg")      # ne-pătrată
        hook = cut_hook(song, d / "hook.wav")
        make_teaser_base(d / "cover.jpg", song, d / "hook.wav", hook["start"], d, "Piesa", "05.03")
        n, dur = imageio_ffmpeg.count_frames_and_secs(str(d / "teaser_base.mp4"))
        assert abs(dur - (15 + CARD_SEC)) < 0.2, dur
        assert next(imageio_ffmpeg.read_frames(str(d / "teaser_base.mp4")))["size"] == (1080, 1920)
        assert Image.open(d / "endcard_bg.jpg").size == (1080, 1920)
        card = json.loads((d / "endcard.json").read_text())
        assert card["version"] == 1 and {e["id"] for e in card["elements"]} == {"placa", "titlu", "piesa", "data"}
        assert "data" not in {e["id"] for e in default_card("X", None)["elements"]}

        # hook la finalul piesei: cartonașul are tot 3 s (liniște unde nu mai e muzică)
        make_teaser_base(d / "cover.jpg", song, d / "hook.wav", 58.0, d / "end", "Piesa")
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(d / "end" / "teaser_base.mp4"))[1] - 18) < 0.2

        png = Image.new("RGBA", (1080, 1920), (0, 0, 0, 0))
        png.paste((255, 0, 0, 255), (0, 1500, 1080, 1700)); png.save(d / "card.png")
        out = export_teaser(d, d / "card.png")
        frames = [np.frombuffer(f, np.uint8).reshape(1920, 1080, 3) for f in list(imageio_ffmpeg.read_frames(str(out)))[1:]]
        assert abs(imageio_ffmpeg.count_frames_and_secs(str(out))[1] - 18) < 0.2
        last, early = frames[-1][1600, 540], frames[30][1600, 540]
        assert last[0] > 200 and last[1] < 60, last        # roșul cartonașului e acolo la final
        assert not (early[0] > 200 and early[1] < 60)      # dar nu în hook
        for bad in [Image.new("RGBA", (500, 500)), Image.new("RGB", (1080, 1920))]:
            bad.save(d / "bad.png")
            assert raises(export_teaser, d, d / "bad.png")
        (d / "nu.png").write_text("nu e imagine"); assert raises(export_teaser, d, d / "nu.png")
    print("OK")
```

- [ ] **Step 2: Run** `cd studio && ../.venv/bin/python test_teaser.py` → FAIL (`ModuleNotFoundError: teaser`).

- [ ] **Step 3: Implement `studio/teaser.py`.**
  - Baza = un singur `ffmpeg -filter_complex`: copertă `-loop 1` → `scale` acoperitor + `crop` 1080×1920 → ramura clară cu zoom lent (`zoompan` sau `scale`+`crop` cu expresie pe `t`, de la 1.0 la ~1.08 pe durata hook-ului; fără tremur: scalează întâi la 2× înainte de zoompan) și ramura blurată (`gblur=sigma≈30`, `eq=brightness=-0.15`) → `xfade=fade:duration=0.5:offset=hook_len-0.5`, durata totală `hook_len + CARD_SEC`.
  - Audio: `hook.wav` + `atrim` din piesă de la `hook_start+hook_len`, `CARD_SEC` s, `afade=out`, `concat`, `apad` + `-t` total (acoperă cazul „piesa se termină”).
  - `endcard_bg.jpg`: același fundal blurat, cu Pillow (`ImageOps.fit` + `GaussianBlur(30)` + luminozitate 0.85), ca editorul să vadă exact fundalul.
  - `export_teaser`: validează cu Pillow (`mode` cu alfa, `size == (1080, 1920)`; altfel `ValueError("cartonașul trebuie să fie PNG transparent 1080x1920")`), apoi `overlay=enable='gte(t,hook_len)'` cu `fade=in:st=hook_len:d=0.3:alpha=1` pe PNG; audio `-c:a copy`. `hook_len` se citește din `endcard.json` (`"start_sec"`, câmp adăugat de `make_teaser_base`).

- [ ] **Step 4: Run** `../.venv/bin/python test_teaser.py` → `OK`.

- [ ] **Step 5: Wire into `run.py`.** `main(inp, out_root, start=None, momente=3, data=None)`; după `normalize(...)` pe hook-uri: `if f["cover"]: render.submit(make_teaser_base, f["cover"], f["audio"], out / "hook.wav", hook["start"], out, f["audio"].stem, data)` în pool-ul de randare existent (dacă nu e video, un `ThreadPoolExecutor` mic pentru el). `argparse`: `--data` („data lansării pe cartonaș, ex. 05.03”). În `find_inputs`, mesajul pentru `cover` devine „caruselul și teaser-ul”. În `test_studio.py` adaugă `teaser_base.mp4`, `endcard_bg.jpg`, `endcard.json` la lista de fișiere.

- [ ] **Step 6: Run** `../.venv/bin/python test_studio.py` și `test_teaser.py` → ambele `OK`.

- [ ] **Step 7: Commit**
```bash
git add studio/teaser.py studio/test_teaser.py studio/run.py studio/test_studio.py
git commit -m "Studio: teaser din copertă cu cartonaș de final"
```

### Task 2: `card.js` — logica pură a cartonașului

**Files:**
- Create: `studio/editor/card.js`
- Create: `studio/editor/card.test.mjs`

**Interfaces:**
- Produces (ES module, fără DOM):
  - `FONTS: string[]` (cele 4 din constrângeri)
  - `wrapLines(measure: (s) => number, text: string, maxWidth: number): string[]` — rupe pe cuvinte, respectă `\n`, rupe forțat cuvintele prea lungi.
  - `hitTest(card, x: number, y: number): string | null` — id-ul elementului de deasupra (ultimul din listă) care conține punctul, ținând cont de `rotation` (grade, în jurul centrului).
  - `toLocal(el, x, y): {x, y}` — punct în coordonatele elementului nerotit.
  - `moveEl(el, dx, dy)`, `resizeEl(el, x, y)` (colțul dreapta-jos trage, minim 40×40), `rotateEl(el, x, y)` (unghiul spre punct, snap la 0/90/180/270 sub 4°) — întorc element nou.
  - `addText(card): card`, `removeEl(card, id): card`, `updateEl(card, id, patch): card` — imutabile, id-uri unice (`text1`, `text2`...).
  - `draw(ctx, card, {background, selected})` — desenează fundalul (dacă e dat), apoi fiecare element: `box` = dreptunghi `fill`/`opacity`; `text` = `bg` (dacă e) + rânduri din `wrapLines` cu `ctx.measureText`, aliniate după `align`, centrate vertical; `selected` = contur + mânere (doar în previzualizare).

- [ ] **Step 1: Write the failing test** `card.test.mjs` (`node:test`, `node:assert`):
  - `wrapLines(s => s.length * 10, "SEE YOU SOON", 80)` → `["SEE YOU", "SOON"]`; `wrapLines(m, "a\nb", 1000)` → `["a", "b"]`; `wrapLines(m, "SUPERCALIFRAGILISTIC", 50)` → fiecare rând `<= 50` și `join("") === "SUPERCALIFRAGILISTIC"`.
  - `hitTest` pe un card cu `box` (0,0,100,100) și `text` peste el la (50,50,100,100): (75,75) → id-ul text-ului; (10,10) → box; (500,500) → `null`.
  - Element (0,0,200,20) rotit 90°: (100,90) → id; (10,10) → `null`.
  - `resizeEl` nu scade sub 40×40; `rotateEl` cu punct exact deasupra centrului → `rotation === 0`, la 2° → 0 (snap).
  - `addText` de două ori → id-uri diferite; `removeEl` scoate doar elementul; originalul nu se schimbă.

- [ ] **Step 2: Run** `node --test studio/editor/` → FAIL (`card.js` lipsește).
- [ ] **Step 3: Implement `card.js`** după interfețele de mai sus.
- [ ] **Step 4: Run** `node --test studio/editor/` → toate trec.
- [ ] **Step 5: Commit** `git add studio/editor/card.js studio/editor/card.test.mjs && git commit -m "Editor cartonaș: logica de desen și transformări"`

### Task 3: Editorul în browser + pagina demo + notele de integrare

**Files:**
- Create: `studio/editor/endcard.js`, `studio/editor/endcard.html`, `studio/editor/README.md`

**Interfaces:**
- Consumes: tot din `card.js` (Task 2); `endcard_bg.jpg`, `endcard.json` (Task 1).
- Produces:
  - `mountEditor(container: HTMLElement, {background: string (URL), card: object, onChange?: (card) => void}) -> {getCard(): object, exportPNG(): Promise<Blob>, destroy(): void}`
  - `renderPNG(card: object) -> Promise<Blob>` — `OffscreenCanvas`/canvas 1080×1920 transparent, `draw` fără fundal și fără selecție, după `await document.fonts.ready`.

- [ ] **Step 1: Implement `endcard.js`.** Canvas intern 1080×1920 scalat CSS la container (păstrează 9:16); Pointer Events cu `setPointerCapture`, coordonate convertite în pixeli 1080×1920; tragere pe element = `moveEl`, pe mânerul de colț = `resizeEl`, pe mânerul de sus = `rotateEl`. Panou lateral pentru elementul selectat: `textarea` text, `input type=color` pentru culoare/`fill`/`bg` (+ bifă „fără fundal”), `range` opacitate și mărime, `select` font din `FONTS`, butoane „+ Text” și „Șterge”; tasta Delete/Backspace șterge elementul selectat când focusul nu e într-un câmp. Fiecare modificare → redesenare + `onChange(card)`. Toate etichetele au `<label>` (accesibilitate), mânerele au min. 44 px pe touch.
- [ ] **Step 2: Implement `endcard.html`** (demo): parametri `?bg=…&card=…` (implicit `endcard_bg.jpg` și `endcard.json` din același folder), `mountEditor`, buton „Exportă” care descarcă `card.png` + `endcard.json`. Se servește cu `python -m http.server` din folderul piesei, după ce copiezi editorul acolo, sau din `studio/` cu parametri.
- [ ] **Step 3: Write `README.md`**: API-ul (`mountEditor`, `renderPNG`), fluxul pentru site (cele 3 puncte din spec: upload MP3 + poză, endpoint care primește PNG + JSON și rulează `export_teaser`, butonul „Editează finalul”), comanda CLI de export.
- [ ] **Step 4: Verify in browser** (Claude in Chrome, pagina demo cu ieșirea din Task 1): selectare, mutare, redimensionare, rotire, text nou, schimbare culoare/font, ștergere; „Exportă” → `card.png` 1080×1920 transparent; `python teaser.py <folder> card.png` → `teaser.mp4`, iar ultimul cadru arată ca previzualizarea. Și pe viewport de telefon (390×844).
- [ ] **Step 5: Commit** `git add studio/editor/ && git commit -m "Editor cartonaș: UI în browser, pagină demo, note de integrare"`, apoi `git push`.
