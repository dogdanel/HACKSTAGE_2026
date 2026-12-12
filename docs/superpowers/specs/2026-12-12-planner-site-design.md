# Planificatorul de lansare în site — design

## De ce
Engine-ul (`planner/planner.py`, `planner/smartlink.py`) e gata și testat, dar e doar cod Python. Artistul trebuie să-l folosească din site-ul Amprenta (`robi-branch`: `amprenta/monitor.py` + `amprenta/static/index.html`), unde deja are login Google și Studio: să-și creeze lansarea, să vadă calendarul și alertele, să completeze checklist-ul și să aibă un smart link public pe care îl pune în bio.

## Obiective
- Secțiune nouă „Lansări” în `index.html`: creare lansare (titlu, dată, single/EP/album), listă de lansări cu bară de progres, alerte, calendar pe faze cu bife, checklist pe categorii cu erorile de validare afișate sub câmp, card de smart link (URL + copiere + statistici).
- Pagină publică de smart link la `/l/<artist>/<piesa>`, fără login: `soon` / `presave` / `live` după data lansării, formular de email cu acord GDPR, click-urile numărate.
- Fiecare artist vede doar lansările lui.

## Non-obiective
- API-uri Spotify/YouTube (completare automată după ISRC), pre-save prin OAuth, notificări email/push, PDF split sheet, „link in bio”.
- Bază de date: site-ul folosește fișiere JSON, rămânem la ele.

## Anti-obiective
- Un artist care vede sau modifică lansările altuia.
- Emailuri de fani salvate fără acord sau expuse public.
- Script injectat prin câmpurile din pagina publică (titlu, artist, ID-uri de pixel).

## Constrângeri (din site-ul existent)
- Server `ThreadingHTTPServer` din stdlib, fără framework; POST-urile acceptă doar `application/json` (protecție CSRF existentă, se păstrează).
- Login: `google_login.py`, sesiuni în memorie (`SESSIONS`), fără un ID de utilizator expus.
- Engine-ul primește `today`: serverul îl calculează în `Europe/Bucharest`, ca pagina să treacă pe „live” la 00:00 ora României.
- Codul planificatorului ajunge pe `robi-branch` prin merge din `bogdan-LaunchPLanner` (folderul `planner/`), ca Studio.

## Abordări
- **A. Modul `amprenta/releases.py` (stocare + logică) + rute subțiri în `monitor.py`. ← ALES.** Testabil fără server, `monitor.py` crește puțin, același stil ca `studio_state` / `run_studio`.
- **B. Tot în `monitor.py`.** Mai puține fișiere, dar `monitor.py` are deja 500 de linii și nu se poate testa fără server.
- **C. Server separat pentru planificator.** Login-ul și sesiunile nu se împart între porturi (cookie per port) → artistul s-ar loga de două ori. Respinsă.

## Cum funcționează
- **Identitate:** `google_login.user_key(headers, port) -> str | None` = ID-ul canalului YouTube al sesiunii (cache în sesiune). Folosit ca proprietar.
- **Stocare:** `amprenta/data/releases/<user_key>.json` = `{release_id: release}`; `amprenta/data/releases/_slugs.json` = `{slug: [user_key, release_id]}`. Scriere atomică (fișier temporar + `os.replace`) sub un singur `threading.Lock`. `release_id` = `secrets.token_hex(8)`.
- **API (doar cu login, altfel 401; JSON):**
  - `GET /api/releases` → lista, fiecare cu `timeline`, `alerts`, `progress`, `checklist`, `page` și `stats` calculate pentru azi.
  - `POST /api/releases` `{title, date, kind}` → creează.
  - `POST /api/releases/field` `{id, key, value}` → `set_field`; `ValueError` → 422 `{error}` cu mesajul în română.
  - `POST /api/releases/task` `{id, task, done}` → `complete`.
  - `POST /api/releases/slug` `{id}` → `reserve_slug` (cu slug-urile luate din `_slugs.json`), actualizează indexul.
  - `POST /api/releases/delete` `{id}` → șterge lansarea și slug-ul ei.
  - `GET /api/releases/fans.csv?id=` → emailurile fanilor (doar proprietarul).
- **Public (fără login):**
  - `GET /l/<artist>/<piesa>` → HTML randat pe server din `page()`, cu tot textul escapat (`html.escape`), pixelii injectați doar din ID-urile deja validate de engine. Slug necunoscut → 404.
  - `POST /l/<slug>/click` `{platform, source}` → `track_click` (țara din header-ul `CF-IPCountry` dacă există, altfel nimic), apoi browserul merge la link.
  - `POST /l/<slug>/fan` `{email, consent}` → `add_fan`; 422 cu mesaj.
  - Limită de corp de 4096 bytes, ca la rutele existente.

## Verificare
- `amprenta/test_releases.py`: stocarea și izolarea între utilizatori, indexul de slug-uri, erorile 422, pagina publică escapată, click/fan.
- În browser (Claude in Chrome): login, creare lansare, checklist cu o eroare, smart link deschis în fereastră privată înainte și după data lansării.

## Decizii luate de mine
- ID-ul utilizatorului = ID-ul canalului YouTube.
- Stocare în fișiere JSON per artist; contoarele de click rămân în lansare (`shortcut` deja notat în engine).
- Pagina publică e randată pe server (merge și fără JS, se indexează, se previzualizează în Instagram).
