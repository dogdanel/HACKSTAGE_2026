# Teaser din copertă + cartonaș de final editabil („see you soon”)

## De ce
Artistul încarcă piesa (MP3) și Studio îi găsește hook-ul (detectorul existent). Din asta vrem un **teaser** gata de postat înainte de lansare: hook-ul peste copertă, iar la final un cartonaș în stilul anunțurilor de festival („SEE YOU SOON”, data, piesa), pe care artistul îl **editează liber în browser**, în aplicație, și apoi îl exportă ca MP4.

## Obiective
- Teaser vertical 1080×1920 = hook-ul principal (≈15 s) peste copertă cu zoom lent + cartonaș de final ≈3 s.
- Cartonașul are stilul **B**: coperta blurată în fundal, o **placă neagră** jos cu textul, data pe un **sticker** colorat.
- Editor nivel **2 (elemente mutabile)**: fiecare element (placă, texte, sticker) se selectează, se trage, se redimensionează, se rotește, se recolorează, i se schimbă textul/fontul/mărimea, se șterge; artistul poate adăuga texte noi. Merge cu mouse și cu degetul.
- **Ce vezi în editor e exact ce iese în MP4.**
- Editorul e un modul JS fără dependențe, ușor de pus în site-ul existent.

## Non-obiective (acum)
- Imagini/logo încărcate, forme, fonturi proprii, animații, straturi (nivel 3).
- Undo/redo, template-uri multiple, alte stiluri (A, C).
- Banner pe clipurile UGC din videoclip sau pe variantele slowed/sped up și pe momentele 2–3: doar hook-ul principal primește teaser.

## Anti-obiective
- **Nu se atinge** încărcarea piesei, detectorul de hook și restul pachetului Studio: teaser-ul doar se adaugă.
- Un export care arată altfel decât editorul (fonturi, rupere de rând) = eșec, chiar dacă „merge”.
- Fără grafica, logo-ul sau numele Beach, Please!: doar atmosfera de afiș de festival.

## Constrângeri
- Studio e Python (CLI `run.py`), ffmpeg prin `imageio_ffmpeg`, Pillow; site-ul existent are stack necunoscut, deci editorul = JS vanilla (ES module), serverul site-ului apelează Python pentru export.
- Teaser-ul se face doar dacă există copertă în `input/` (fără copertă: mesaj „sar peste teaser”, ca la celelalte).

## Abordări
- **A. Browserul trimite JSON, Python desenează cartonașul (Pillow).** Date curate, exportul se reface pe server; dar browserul și Pillow desenează textul diferit, deci exportul poate să nu arate ca editorul.
- **B. Browserul desenează cartonașul ca PNG transparent, Python doar îl lipește. ← ALES.** WYSIWYG garantat, Python mic; JSON-ul se păstrează pentru reeditare. Dezavantaj: serverul nu poate regenera cartonașul fără browser.
- **C. Totul în browser (ffmpeg.wasm).** ~30 MB, export lent pe telefon. Respinsă.

Ales B: garanția „arată exact ca în editor” contează cel mai mult pentru artist. A rămâne posibilă mai târziu pe același JSON.

## Cum funcționează

### 1. Python: baza teaser-ului (`studio/teaser.py`, apelat din `run.py`)
`make_teaser_base(cover, song, hook_start, out_dir, date=None)` scrie în folderul piesei:
- `teaser_base.mp4`: 0–15 s coperta cu zoom lent (Ken Burns) + `hook.wav`; apoi ≈3 s coperta blurată, întunecată ușor, cu o tranziție scurtă (≈0,5 s) din imaginea clară; audio = piesa continuă de la sfârșitul hook-ului, cu fade-out pe cele 3 s.
- `endcard_bg.jpg`: fundalul cartonașului (aceeași copertă blurată 1080×1920), pentru previzualizarea din editor.
- `endcard.json`: cartonașul implicit (schema mai jos), cu „SEE YOU SOON”, titlul piesei (numele fișierului audio), data (`--data 5.03` în CLI; fără ea, sticker-ul nu apare).

`export_teaser(out_dir, card_png, dst)`: pune PNG-ul peste `teaser_base.mp4` doar pe intervalul cartonașului, cu fade-in scurt → `teaser.mp4`. Validează PNG-ul (1080×1920, cu transparență) și refuză altceva. Rulabil și din CLI: `python teaser.py output/piesa card.png`.

`run.py`: un apel nou după tăierea hook-ului, în paralel cu celelalte randări; argument nou `--data`. Nimic altceva nu se schimbă.

### 2. JS: editorul (`studio/editor/endcard.js` + pagină demo `endcard.html`)
API pentru site:
- `mountEditor(container, {background, card, onChange})`: canvas 9:16 scalat la container, cu previzualizare live.
- `renderPNG(card) → Promise<Blob>`: PNG transparent 1080×1920.
- **O singură funcție de desen** (`draw(ctx, card)`) folosită și la previzualizare, și la export: de aici vine garanția WYSIWYG (inclusiv ruperea textului pe rânduri, făcută tot de ea).
- Interacțiune: click/tap selectează (contur + mânere); tragere = mutare; colț = redimensionare; mâner de sus = rotire; panou lateral pentru elementul selectat: text, culoare text, culoare fundal, opacitate, font, mărime; butoane „+ Text” și „Șterge”. Pointer Events (mouse + touch).
- Fonturi: o listă fixă de fonturi de sistem (Arial Black, Impact, Helvetica, Georgia); editorul așteaptă `document.fonts.ready` înainte de export.
- Pagina demo încarcă `endcard_bg.jpg` + `endcard.json` și are „Exportă” care descarcă `card.png` și `endcard.json`.

### Schema `endcard.json`
```json
{"version": 1, "width": 1080, "height": 1920, "elements": [
  {"id": "placa", "type": "box", "x": 0, "y": 1420, "w": 1080, "h": 300, "rotation": 0, "fill": "#000000", "opacity": 1},
  {"id": "titlu", "type": "text", "x": 60, "y": 1470, "w": 960, "h": 140, "rotation": 0,
   "text": "SEE YOU SOON", "font": "Arial Black", "size": 120, "color": "#ffffff", "align": "left", "bg": null},
  {"id": "data", "type": "text", "x": 780, "y": 1360, "w": 260, "h": 110, "rotation": 5,
   "text": "05.03", "font": "Arial Black", "size": 84, "color": "#000000", "align": "center", "bg": "#ffe14d"}
]}
```
Două tipuri: `box` (placa) și `text` (cu `bg` opțional = sticker). Coordonate în pixelii finali 1080×1920; rotația în grade în jurul centrului.

### Ce intră acum și ce rămâne pentru integrare
Acum, pe `bogdan-HOOK_DETECTOR`: `studio/teaser.py`, apelul din `run.py` (+ `--data`), editorul `studio/editor/` cu pagina demo, testele. **Integrarea în site (`robi-branch`, `amprenta/`) o face altcineva**, după notele din `studio/editor/README.md`:
- site-ul primește azi doar link YouTube, fără poză: trebuie adăugat upload de MP3 și de poză (sau thumbnail-ul YouTube ca rezervă), altfel teaser-ul nu se generează;
- un endpoint care primește PNG-ul (și JSON-ul) și rulează `export_teaser`;
- butonul „Editează finalul” care montează editorul cu `endcard_bg.jpg` + `endcard.json` din folderul piesei.

### Fluxul în aplicație
Artistul încarcă MP3 (+ coperta) → Studio face hook-ul și `teaser_base.mp4` → editorul se deschide cu `endcard_bg.jpg` + `endcard.json` → artistul editează → „Exportă” trimite PNG-ul (și JSON-ul, pentru reeditare) la server → serverul rulează `export_teaser` → `teaser.mp4`.

## Verificare
- `test_studio.py` (date sintetice, cu copertă): există `teaser_base.mp4` (1080×1920, durata ≈ hook + 3 s), `endcard_bg.jpg`, `endcard.json` valid; `export_teaser` cu un PNG generat în test (un pătrat roșu) → `teaser.mp4`: cadrul din cartonaș are roșu acolo, un cadru din hook nu; PNG de altă mărime e refuzat.
- Editorul: verificat în browser pe pagina demo (mutare, redimensionare, rotire, text nou, ștergere, export), inclusiv că PNG-ul exportat arată ca previzualizarea.

## Decizii luate de mine (de verificat)
- Cartonaș de 3 s, muzica continuă după hook cu fade-out (nu liniște).
- Doar hook-ul principal primește teaser.
- Data vine din `--data`; textul implicit „SEE YOU SOON” + titlul din numele fișierului.
- Patru fonturi de sistem; fără undo.

## Lăsat constructorului
Formula exactă a zoom-ului și a blurului, mărimea mânerelor, aspectul panoului lateral, cum se scalează canvas-ul pe ecrane mici.
