# Planificatorul de lansare în site — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Artistul își gestionează lansările (calendar, checklist, alerte, progres) în site-ul Amprenta, iar fiecare lansare are un smart link public la `/l/<artist>/<piesa>`.

**Architecture:** Engine-ul `planner/` rămâne neschimbat. Pe `robi-branch` se adaugă `amprenta/releases.py` (stocare JSON per artist + logica rutelor + HTML-ul paginii publice), rute subțiri în `amprenta/monitor.py`, un `user_key` în `google_login.py` și secțiunea „Lansări” în `amprenta/static/index.html`.

**Tech Stack:** Python stdlib (`http.server`, `json`, `html`, `zoneinfo`, `threading`), JS vanilla în `index.html`; fără dependențe noi.

**Spec:** `docs/superpowers/specs/2026-12-12-planner-site-design.md`

## Global Constraints
- Lucrul se face pe `robi-branch`, după `git merge origin/bogdan-LaunchPLanner` (aduce `planner/`). `planner/*.py` nu se modifică.
- `today` = `datetime.now(ZoneInfo("Europe/Bucharest")).date()`, calculat într-un singur loc (`releases.today()`).
- POST-uri: doar `Content-Type: application/json`, corp citit cu limita de 4096 bytes, ca rutele existente din `monitor.py`.
- Erorile engine-ului (`ValueError`) → HTTP 422 `{"error": "<mesajul în română>"}`; fără login → 401; lansare a altcuiva sau inexistentă → 404 (nu 403: nu confirmăm că există).
- Fișiere: `amprenta/data/releases/<user_key>.json`, `amprenta/data/releases/_slugs.json`; scriere atomică (`tmp` + `os.replace`) sub `LOCK = threading.Lock()`.
- Tot textul din pagina publică trece prin `html.escape`; în `<script>` doar ID-uri de pixel validate de engine.
- Texte UI în română, stilul vizual al paginii existente (clasele `block`, `btn`, `btn quiet`).

## Review Focus
- **Doi artiști cu aceeași piesă** („Vara”): slug-urile nu se ciocnesc (`-2`), iar fiecare vede doar lansarea lui → test în Task 1.
- **Titlu/artist cu `<script>` sau ghilimele**: pagina publică le afișează ca text → test în Task 1.
- **Corp JSON stricat, câmp lipsă, tip greșit (`value` număr la ISRC)**: 400/422 cu mesaj, nu 500 și nu fișier corupt → test în Task 1 (`handle_api` cu corp greșit).
- **Două salvări simultane** (artistul bifează un task în timp ce un fan dă click): ambele modificări ajung în fișier → test cu thread-uri în Task 1.
- **Lansare ștearsă după ce link-ul a fost distribuit**: `/l/...` dă 404 curat, iar slug-ul devine liber → test în Task 1.

---

### Task 1: `amprenta/releases.py` — stocare, API și pagina publică (fără HTTP)

**Files:**
- Create: `amprenta/releases.py`, `amprenta/test_releases.py`
- Modify: `google_login.py` (adaugă `user_key`)

**Interfaces:**
- Consumes: `planner.new_release, set_field, complete, timeline, alerts, progress, checklist`; `smartlink.reserve_slug, page, add_fan, track_click, stats` (importate cu `sys.path.insert(0, ROOT/"planner")`).
- Produces:
  - `DATA: Path` (implicit `amprenta/data/releases`, suprascris în teste), `LOCK`
  - `today() -> date`
  - `handle_api(user: str, method: str, path: str, body: dict | None, query: dict) -> tuple[int, dict | str]` — toate rutele `/api/releases*` din spec; pentru `fans.csv` întoarce `(200, "<csv>")`.
  - `public_page(slug: str) -> tuple[int, str]` — HTML-ul complet al smart link-ului sau `(404, "...")`.
  - `public_post(slug: str, action: str, body: dict, country: str | None) -> tuple[int, dict]` — `action` ∈ `{"click", "fan"}`.
  - `google_login.user_key(headers, port) -> str | None` — ID-ul canalului YouTube al sesiunii (un apel `channels.list(mine=True, part="id")`, păstrat în cache într-un dict `USER_KEYS[sid]`); `None` dacă nu e logat.

- [ ] **Step 1: Write the failing tests** în `amprenta/test_releases.py` (script cu `main()` + `print("OK")`, ca `test_planner.py`; `DATA` mutat într-un `tempfile.TemporaryDirectory()`):
  - creare de A și de B → fiecare `GET /api/releases` vede doar lansarea lui; `handle_api("B", "POST", "/api/releases/field", {"id": id_lui_A, ...})` → 404.
  - `field` cu `{"key": "isrc", "value": "gresit"}` → 422 și `"ISRC" in body["error"]`; `{"key": "isrc", "value": 123}` → 422; corp `None` / fără `id` → 400.
  - A și B, ambele cu artistul „Ana” și piesa „Vara”, rezervă slug → `ana/vara` și `ana/vara-2`; `_slugs.json` le conține pe amândouă.
  - `public_page("ana/vara")` înainte de dată → conține `"Pre-Save"` (după ISRC + link de pre-save) sau starea `soon`; cu `today` mutat (monkeypatch pe `releases.today`) la data lansării → conține link-ul Spotify.
  - titlu `"<script>alert(1)</script>"` → HTML-ul conține `&lt;script&gt;` și nu `<script>alert`.
  - `public_post("ana/vara", "fan", {"email": "x@y.ro", "consent": False}, None)` → 422; cu `True` → 200 și apare în `fans.csv` al lui A; `click` cu `platform="spotify"` → `stats` din `GET` are `total_clicks == 1`.
  - 20 de thread-uri care fac `click` în paralel cu 20 de `task` → la final `total_clicks == 20` și task-ul bifat.
  - `delete` → `public_page("ana/vara")[0] == 404`, iar o nouă rezervare a lui B pentru „Vara” poate lua `ana/vara`.
- [ ] **Step 2: Run** `cd amprenta && python test_releases.py` → FAIL (`ModuleNotFoundError: releases`).
- [ ] **Step 3: Implement `releases.py`.** Fiecare modificare: `with LOCK:` citește fișierul artistului → aplică funcția din engine → scrie atomic. Validează forma corpului (`dict`, `id` string, `key` string) înainte de engine → 400. `GET /api/releases` întoarce lista sortată după dată, fiecare cu `timeline/alerts/progress/checklist/page/stats` pentru `today()`. Pagina publică: un template HTML în modul (string cu `{}` umplut doar cu valori `html.escape`-ate), mobil-first, coperta + titlu + butoane (`<a>` care face `fetch(".../click", {keepalive:true})` și apoi navighează), formular de email cu checkbox de acord obligatoriu, pixeli Meta/TikTok/GA doar dacă există.
- [ ] **Step 4: Implement `google_login.user_key`.**
- [ ] **Step 5: Run** `python test_releases.py` → `OK`; `cd ../planner && python test_planner.py` → `OK` (engine neatins).
- [ ] **Step 6: Commit** `git add amprenta/releases.py amprenta/test_releases.py google_login.py && git commit -m "Lansări: stocare per artist, API și pagina publică de smart link"`

### Task 2: Rutele în `amprenta/monitor.py`

**Files:**
- Modify: `amprenta/monitor.py`, `.gitignore` (adaugă `amprenta/data/releases/`)

**Interfaces:**
- Consumes: `releases.handle_api`, `releases.public_page`, `releases.public_post`, `google_login.user_key` (Task 1).
- Produces: rutele HTTP din spec.

- [ ] **Step 1: Wire routes.** În `do_GET`: `/api/releases*` → `user_key` (sau 401) → `handle_api`; `fans.csv` cu `Content-Type: text/csv; charset=utf-8` și `Content-Disposition: attachment`; `/l/<slug>` → `public_page` ca `text/html; charset=utf-8`. În `do_POST`: extinde lista de căi permise cu `/api/releases`, `/api/releases/field|task|slug|delete` și `/l/<slug>/click|fan` (regex `^/l/[a-z0-9-]+/[a-z0-9-]+/(click|fan)$`), păstrând verificarea `application/json` și limita de 4096 bytes; țara din `self.headers.get("CF-IPCountry")`.
- [ ] **Step 2: Verify** pornind serverul (`python amprenta/monitor.py --limit 5 --no-tv --port 8041`) și cu `curl`: `GET /api/releases` fără cookie → 401; `GET /l/nu/exista` → 404; `POST /l/x/y/fan` cu `Content-Type: text/plain` → 400.
- [ ] **Step 3: Commit** `git add amprenta/monitor.py .gitignore && git commit -m "Lansări: rutele în server"`

### Task 3: Secțiunea „Lansări” în `amprenta/static/index.html`

**Files:**
- Modify: `amprenta/static/index.html`

**Interfaces:**
- Consumes: `/api/releases*` (Task 2), răspunsul `GET /api/releases` (Task 1).

- [ ] **Step 1: Implement UI.** Secțiune `<section class="block" aria-labelledby="h-rel">` după Studio, vizibilă doar logat (folosește răspunsul existent de la `/api/me`): formular „Lansare nouă” (titlu, dată `type=date`, tip); pentru fiecare lansare un card cu: bara de progres (`<progress>` + „N% pregătit”), alertele (roșu/galben, cu text, nu doar culoare), calendarul grupat pe fază cu checkbox-uri (POST `task`), checklist-ul grupat pe categorie (input potrivit tipului: text, `select` pentru distribuitor/status, checkbox pentru bool, câmpuri `width/height/format` pentru copertă, rânduri nume+% pentru split-uri) salvat la `change`, cu mesajul 422 afișat sub câmp (`aria-describedby`); cardul de smart link: buton „Rezervă link” (POST `slug`), URL-ul complet cu buton de copiere, modul curent, click-uri pe platforme/țări/surse, număr de fani și link „Descarcă emailurile (CSV)”; buton „Șterge lansarea” cu confirmare în pagină (nu `confirm()`). Toate valorile din server trec prin `esc()` existent.
- [ ] **Step 2: Verify in browser** (Claude in Chrome, server pornit ca în Task 2, logat cu Google): creează o lansare → apare calendarul și progresul; ISRC greșit → mesaj sub câmp; completează artist, ISRC, link pre-save, Spotify → rezervă link → deschide `/l/...` (fereastră privată): pre-save; email fără acord → mesaj; cu acord → apare în CSV; și pe viewport 390×844.
- [ ] **Step 3: Commit** `git add amprenta/static/index.html && git commit -m "Lansări: secțiunea din dashboard"`, apoi `git push`.
