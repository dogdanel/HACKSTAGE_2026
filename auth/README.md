# Autentificare: TikTok, Spotify, YouTube Music

Artistul își conectează conturile prin OAuth 2.0 (authorization code). Doar Python stdlib, fără dependențe.

- `oauth.py`: `start` → link de login, `finish` → token-uri, `access_token` → token valid (se reîmprospătează singur).
- `server.py`: pagină demo cu „Conectează / Deconectează” pentru fiecare platformă.
- `test_oauth.py`: self-check fără rețea (`python test_oauth.py` → `OK`).

## Cheile aplicațiilor (variabile de mediu, niciodată în git)

| Platformă | Unde creezi aplicația | Variabile | Redirect URI de înregistrat |
|---|---|---|---|
| Spotify | developer.spotify.com/dashboard | `SPOTIFY_CLIENT_ID`, `SPOTIFY_CLIENT_SECRET` | `http://127.0.0.1:8050/callback/spotify` (Spotify nu acceptă `localhost`, doar `127.0.0.1`) |
| TikTok | developers.tiktok.com → app cu Login Kit (Web) | `TIKTOK_CLIENT_KEY`, `TIKTOK_CLIENT_SECRET` | `https://<domeniul tău>/callback/tiktok` (TikTok cere https: local, printr-un tunel ca ngrok + `BASE_URL`) |
| YouTube Music | console.cloud.google.com → OAuth client „Web application”, YouTube Data API v3 activat | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `http://127.0.0.1:8050/callback/youtube_music` |

YouTube Music nu are API sau login separat: se conectează contul Google cu permisiunea `youtube.readonly`.

```bash
export SPOTIFY_CLIENT_ID=... SPOTIFY_CLIENT_SECRET=...
export GOOGLE_CLIENT_ID=... GOOGLE_CLIENT_SECRET=...
export TIKTOK_CLIENT_KEY=... TIKTOK_CLIENT_SECRET=... BASE_URL=https://xyz.ngrok.app   # doar pentru TikTok
python server.py
```

## Permisiuni cerute (în `PROVIDERS`, ușor de schimbat)
- Spotify: `user-read-email`, `user-read-private`
- TikTok: `user.info.basic`, `video.upload` (clipul Studio ajunge ciornă în inboxul TikTok al artistului)

## TikTok din panou (Lansare → „Conectează TikTok”)

Lansarea automată trimite clipul `ugc.mp4` din Studio ca **ciornă** în TikTok: artistul primește notificare, pune sunetul și descrierea și postează. Ciorna merge fără auditul TikTok; postarea directă ar ieși doar privată până la audit.

1. developers.tiktok.com → **Manage apps → Connect an app**.
2. Adaugă produsele **Login Kit** și **Content Posting API** (fără „Direct Post”), cu scope-urile `user.info.basic` și `video.upload`.
3. Login Kit → Redirect URI: `https://monitor-production-aff4c128.up.railway.app/tiktok/callback`.
4. Până la review, pune contul TikTok al artistului la **Sandbox → Target users**.
5. Pe Railway (serviciul monitor) pune `TIKTOK_CLIENT_KEY` și `TIKTOK_CLIENT_SECRET`, apoi în panou: Lansare → „Conectează TikTok”.

Token-urile stau în `amprenta/data/tiktok.json` (în volum, ignorat de git).
- Google: `youtube.readonly`, cu `access_type=offline` ca să primim refresh token

## Integrarea în site
- `start(...)` întoarce `pending`: se ține pe server, în sesiunea artistului, până vine callback-ul (nu în browser).
- `finish(...)` întoarce un dict JSON cu token-urile: se salvează per artist și per platformă. Conține token-uri de acces: tratează-l ca pe o parolă (fișier/coloană care nu se servește public).
- Înainte de fiecare apel la API: `token, tokens = access_token(tokens)` și salvează `tokens` dacă s-a schimbat.
- Erorile sunt `AuthError`, cu mesaj în română pentru artist.
