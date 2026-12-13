# Play Prints Hub

Hub pentru artiști: află unde le cântă piesele la radio și TV, găsește momentul cel mai puternic al piesei, face clipurile pentru social media și pregătește lansarea.

Proiect făcut la HackStage 2026.

## Ce face

Totul se folosește dintr-un singur panou web, servit de `amprenta/monitor.py`.

| Tab | Ce face |
|---|---|
| **Tablou de bord** | Difuzările din ultimele ore, cifrele ultimului videoclip de pe YouTube și rapoartele CSV pe perioadă sau pe locație. |
| **Piese** | Piesele urmărite. Adaugi o piesă din fișierul MP3; serverul îi face o amprentă audio și o caută pe toate posturile. |
| **Studio de conținut** | Din videoclip sau din piesă: hook-ul, clipurile UGC verticale, Spotify Canvas, variantele sped up și slowed + reverb, teaserul din copertă. |
| **Lansare** | Pui piesa și ziua lansării. Calendarul invers, checklist-ul (ISRC, copertă, distribuitor), smart link-ul cu pre-save și clipurile Studio se fac singure. Clipul poate ajunge ciornă în TikTok. |
| **Zone fierbinți** | Momentul cel mai reascultat din clipul YouTube sau, din MP3-ul încărcat, momentul cel mai puternic după energie, ritm și repetare. |
| **Posturi** | Cele aproape 900 de posturi de radio și canale TV de muzică din România ascultate continuu și care dintre ele răspund acum. |

Aplicația Android **Amprenta Live** (`android/`) ascultă prin microfon într-o locație fizică, de exemplu un club sau un mall, și trimite mostre la server.

## Pornire locală

Ai nevoie de Python 3.12+, ffmpeg și Node.js. yt-dlp folosește Node pentru provocările JS ale YouTube.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r amprenta/requirements.txt -r studio/requirements.txt
cd amprenta
python monitor.py --limit 5 --no-tv --parallel 2     # http://localhost:8040
```

- Fără argumente, `monitor.py` ascultă toate posturile odată (`--parallel 150`). Pe laptop pornește cu câteva posturi, ca mai sus.
- De pe `127.0.0.1` ești administrator fără parolă: poți adăuga piese, porni Studio și vedea lansările.
- La prima pornire, baza de amprente se construiește din `amprenta/amprente/`, unde sunt cele 20 de piese din repo.

## Configurare

Variabilele de mediu sunt opționale local și se pun ca Variables pe Railway.

| Variabilă | La ce folosește |
|---|---|
| `AMPRENTA_ADMIN` | Parola panoului pe server. Fără ea, pe server panoul e doar de citit. |
| `AMPRENTA_TOKEN` | Cheia pe care o scriu telefoanele în Amprenta Live. |
| `AMPRENTA_OPEN=1` | Doar pentru demo: panoul merge fără parolă pentru oricine are adresa. |
| `YT_API_KEY` | Vizualizările și aprecierile clipurilor, prin YouTube Data API v3. |
| `YT_RELAY=1` | Studio pornit dintr-un link așteaptă ca un laptop cu `amprenta/releu.py` să aducă clipul. |
| `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` | Clipul Studio ajunge ciornă în TikTok. Pașii sunt în [auth/README.md](auth/README.md). |
| `ANTHROPIC_API_KEY` | Descrierile pentru postări, scrise de Studio. |

**YouTube blochează serverele din cloud** („Sign in to confirm you're not a bot”). Pe Railway, piesele se adaugă din fișier, iar clipurile din link trec prin releul de pe laptop (`YT_RELAY`).

## Deploy

Monitorul și panoul rulează pe Railway, cu `Dockerfile` și un volum montat pe `/app/amprenta/data`. Pagina de prezentare `hub/` stă pe Vercel. Pașii, costurile și ce nu merge încă pe server sunt în [DEPLOY.md](DEPLOY.md).

## Structura

```
amprenta/    monitorul radio/TV, panoul web (static/index.html), amprentele, testele
studio/      hook, clipuri UGC, Canvas, variante, teaser (rulează și singur: studio/README.md)
planner/     calendarul lansării, checklist-ul, smart link-ul (fără dependențe)
auth/        conectarea cu TikTok, Spotify, YouTube Music (OAuth)
android/     aplicația Amprenta Live
hub/         pagina de prezentare (Vercel)
prezentare/  scripturile pentru clipul de prezentare
```

## Teste

Fiecare test e un self-check care afișează `ok` și nu atinge datele reale.

```bash
cd amprenta && python test_fp.py && python test_listen.py && python test_releases.py && python test_ytinfo.py && python test_video_upload.py
cd ../planner && python test_planner.py
cd ../auth && python test_oauth.py
cd ../studio && python test_studio.py
```

## Ce urmează

Idei din planul inițial, încă neconstruite:

- analytics unificat: TikTok, Instagram, Spotify și YouTube într-un singur loc, plus alertă când sound-ul începe să fie folosit;
- fani: lista de emailuri din smart link, superfanii, kituri de challenge;
- promovare: EPK generat automat și texte de pitching pentru playlisturi și radio;
- business: split sheets, evidența veniturilor, cereri de booking;
- colaborare: producători, videografi și creatori pentru campanii cu sound-ul piesei.
