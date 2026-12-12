# Urcarea pe Vercel și Railway

Două bucăți:

| Ce | Unde | De ce acolo |
|---|---|---|
| Pagina de prezentare `hub/` (HTML static) | Vercel | static, CDN, fără server |
| Monitorul Amprenta (`amprenta/monitor.py`): radio și TV non-stop, panoul cu Studio, Lansare și Fani, primirea probelor de la telefoane | Railway | rulează continuu, are nevoie de ffmpeg și de un disc care rămâne (volum) |

Vercel singur nu ajunge: funcțiile lui rulează doar cât durează o cerere și nu au disc permanent, iar monitorul ascultă 900 de posturi fără oprire.

## 1. Railway (monitorul)

Fișierele sunt gata în repo: `Dockerfile` (Railway îl găsește singur) și `.dockerignore`. Fără `railway.json`: Railway l-a declarat învechit (merge până la 1 dec. 2026), iar înlocuitorul (`.railway/railway.ts`) se generează doar după ce proiectul există (`railway config init`).

1. `railway login`, apoi în rădăcina repo-ului `railway init` (proiect nou) și `railway up`.
   Varianta din interfață: New Project → Deploy from GitHub repo → `dogdanel/HACKSTAGE_2026`, branch `endimion-branch`.
2. **Volum:** în serviciu, Settings → Volumes → montat pe `/app/amprenta/data`. Acolo stau baza de amprente,
   lansările (cu emailurile fanilor), lista de posturi, probele și clipurile Studio. La prima pornire baza se
   construiește singură din `amprenta/amprente/` (cele 20 de piese din repo).
3. **Variables:**
   - `AMPRENTA_ADMIN`: parola panoului. Fără ea panoul e doar de citit și nimeni nu poate adăuga piese, porni Studio sau vedea lansările.
     Browserul o cere la deschidere; numele de utilizator poate fi orice.
   - `AMPRENTA_TOKEN`: cheia pe care o scriu telefoanele în aplicație.
   - `PARALLEL` (opțional, implicit 60): câte capturi de radio rulează odată. Cu 60, un tur complet prin toate posturile durează sub două minute (măsurat pe 12 dec. 2026). Mai mic = mai ieftin, tur mai lung.
   - `AMPRENTA_OPEN=1` (doar pentru demo): panoul merge fără parolă pentru oricine are adresa, inclusiv adăugarea și ștergerea pieselor și Studio. Șterge variabila după demo și parola `AMPRENTA_ADMIN` e cerută din nou.
   - `YT_RELAY=1`: YouTube blochează serverele Railway („Sign in to confirm you're not a bot”). Cu variabila asta, Studio pornit dintr-un link așteaptă ca un laptop să descarce clipul și să-l urce. Pe laptop rulează, cât ține demo-ul: `AMPRENTA_TOKEN=<cheia telefoanelor> python amprenta/releu.py https://<nume>.up.railway.app`.
   - `ANTHROPIC_API_KEY` (opțional): pentru descrierile generate de Studio. Pe laptop le face `claude -p`; pe server nu există.
4. Settings → Deploy → Healthcheck Path: `/health`.
5. Networking → Generate Domain. Rezultă o adresă `https://<nume>.up.railway.app`.
6. Verificare: `https://<nume>.up.railway.app/health` răspunde `{"ok": true}`, iar panoul cere parola.

**Telefoanele:** în Amprenta Live, la adrese se scrie `https://<nume>.up.railway.app` (fără port), locul și cheia din `AMPRENTA_TOKEN`.

**Ce nu merge încă pe server:** butonul „Conectează-te cu Google”. Clientul Google actual e de tip Desktop și
acceptă doar `localhost`. Pentru server trebuie un client OAuth de tip Web în Google Cloud, cu adresa
`https://<nume>.up.railway.app/oauth2callback`, și o mică schimbare în `google_login.py`.

**Cost estimat:** măsurat pe laptop cu 40 de capturi în paralel: ~0,37 nuclee, 1,7 GB RAM, ~50 GB/lună trafic
ieșit. După prețurile Railway (RAM 10 $/GB/lună, CPU 20 $/vCPU/lună, ieșire 0,05 $/GB), cam 27-35 $ pe lună pe
planul Hobby (5 $ incluși) sau Pro (20 $ incluși). Volumul: 0,15 $/GB/lună.

## 2. Vercel (pagina hub)

1. Înlocuiește adresa panoului din pagină cu domeniul Railway:
   `sed -i 's#http://127.0.0.1:8040/#https://<nume>.up.railway.app/#g' hub/index.html`
2. `cd hub` și `vercel deploy --prod` (după `vercel login`). Se urcă din folderul local, deci intră și
   `hub/media/` (clipul, sunetele, APK-ul), care nu e în git.

**Atenție la `hub/media/`:** conține material din videoclipul oficial al piesei („Atâtea inimi”). Publicat pe
Vercel devine public. Se urcă doar cu acordul deținătorilor drepturilor (pentru juriu, Global Records).
Fără `hub/media/`, pagina merge, dar clipul, sunetele și descărcarea aplicației lipsesc.

Planul Hobby de la Vercel e gratuit, dar e doar pentru proiecte necomerciale. Pentru un produs vândut, Pro.
