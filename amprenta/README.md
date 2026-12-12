# Amprenta: piesele tale la radio și TV, live

Modulul ia o piesă, îi face amprenta audio, apoi ascultă posturile de radio online din România. Fiecare post e ascultat 10 secunde la fiecare 30 de secunde. Dacă piesa e difuzată, apare în dashboard cu postul, ora și momentul din piesă.

Folosește doar Python, numpy, Pillow și ffmpeg. Nu are servicii plătite sau chei API.

## Pornire

```powershell
pip install -r requirements.txt
python fp.py add "https://www.youtube.com/watch?v=vAVQBYoljO0" --artist "Florian Rus x Holy Molly" --title "Atâtea inimi"
python monitor.py
```

Dashboard: http://localhost:8040

Pe Windows, setează `$env:PYTHONUTF8 = "1"` înainte, pentru diacritice.

## Interfața

- **Ultimele 2 ore, pe piese**: fiecare piesă cu imaginea amprentei (spectrograma și vârfurile după care e recunoscută). Fiecare linie verde pe bandă e o difuzare.
- **Difuzări găsite**: jurnalul live, cu postul, ora și secunda din piesă.
- **Panoul piesei** (click pe o piesă): posturile care au difuzat-o, ordonate după numărul de difuzări, cu diferența față de perioada anterioară. Perioade: azi, 24 h, 7 zile, 30 zile sau o zi aleasă. Graficul în timp e pe ore până la 2 zile și pe zile peste. Trendul compară perioada cu cea de aceeași lungime dinainte: „în creștere” de la +20%, „în scădere” de la −20%, „nou” dacă înainte n-a rulat deloc.
- **Adaugă piesă**: link YouTube, artist și titlu. Piesa intră în căutare în cel mult 30 s.
- Animațiile (Motion 12, inclus local în `static/vendor/`) apar doar la date noi: rândul care intră în jurnal, linia nouă pe bandă, cifra care se schimbă. Se opresc când sistemul cere mișcare redusă.

## Date și rapoarte

Tot ce prinde monitorul se salvează în `data/amprente.db` (SQLite): piesele, amprentele, fiecare difuzare (ora, postul, minutul din piesă, scorul) și starea fiecărui post. Datele rămân după oprire și repornire.

Raportul se exportă CSV (separator `;`, UTF-8 cu BOM, se deschide direct în Excel):
- sus pe pagină: toate piesele, pe 24 h, 7 zile, 30 de zile sau un an;
- în panoul unei piese: doar piesa respectivă, pe perioada aleasă acolo (inclusiv o zi anume).

Două feluri: **Rezumat** (artist, piesă, post, număr de difuzări, prima și ultima) și **Difuzări** (fiecare detecție cu data și ora).

## Regula de numărare

O difuzare se numără o singură dată pe post: aceeași piesă pe același post în 5 minute, sau cu același moment de început (±60 s), e aceeași difuzare. Verificarea se face în baza de date, deci ține și după repornirea monitorului.

## Harta

În panoul piesei, harta arată posturile care au difuzat-o; mărimea punctului crește cu numărul de difuzări. Locul vine din coordonatele radio-browser, altfel din orașul din numele postului sau din județ (`locuri.py`, ~556 din 935 posturi). Rețelele naționale, posturile doar online și TV-ul n-au un loc anume și sunt listate sub hartă. Conturul României: Natural Earth 1:50m (domeniu public).

## TV

Canalele TV de muzică sunt în `tv.json`, cu adresele HLS din player-ele oficiale ale posturilor (Kiss TV, Magic TV, Rock TV, Atomic TV, Tele7music, Party Mix, Taraf TV, Favorit TV, Etno TV, TV AS). Se ascultă doar sunetul (`-vn`), dar HLS descarcă și video (2-5 Mbps pe canal). Pe o rețea obișnuită, rulează cu `--parallel 40` ca radioul să lase loc TV-ului, sau `--no-tv`.

API local: `GET /api/state`, `GET /api/song?id=&from=&to=` (secunde epoch), `GET /api/export?from=&to=&kind=rezumat|difuzari[&id=]` (CSV), `POST /api/songs` (JSON, doar linkuri YouTube).

## Cum funcționează

1. **Amprenta** (`fp.py`): audio mono la 11.025 Hz, apoi spectrogramă. Pe ea se caută vârfurile locale, cele mai puternice 25 pe secundă (constelația). Fiecare vârf se leagă de următoarele 6, iar o pereche devine un hash din frecvența 1, frecvența 2 și distanța în timp. Metoda e cea publicată de Wang în 2003, adică algoritmul de bază din Shazam.
2. **Căutarea**: hash-urile mostrei de 10 s se caută în bază. Pentru fiecare piesă se numără câte hash-uri au același decalaj în timp. Piesa cu cele mai multe voturi aliniate câștigă dacă are cel puțin 12 voturi și de minimum 2 ori mai multe decât următoarea. Decalajul dă și secunda din piesă.
3. **Posturile** (`monitor.py`): lista vine de la radio-browser.info (935 de posturi RO pe 12 dec 2026) și se salvează local. Implicit se ascultă primele 60 după popularitate, iar `--limit 0` înseamnă toate.
4. **Difuzări**: aceeași piesă detectată pe același post în 5 minute se numără o singură dată.

Audio-ul descărcat pentru amprentare se șterge imediat. În bază rămân doar hash-urile și o imagine a amprentei. `.gitignore` ține audio-ul și baza de date în afara repo-ului, care e public.

## Ce am măsurat (12 dec 2026)

| Test | Rezultat |
|---|---|
| 90 s înregistrate de pe Kiss FM; mostră de 10 s din ele, comprimată mp3 32k, filtrată 200-3.500 Hz și cu zgomot | găsită la secunda 40,0 exact, scor 151 (33 cu zgomot de 3 ori mai puternic) |
| 10 s de pe Digi FM căutate în aceeași bază | scor 1, deci respinsă corect |
| `python test_fp.py` (piese sintetice) | trece |
| Monitorul pe primele 15 posturi | 13 răspund, 2 nu dau audio (Dance FM, Super Manele) |
| Amprentarea unei piese de 90 s / căutarea unei mostre de 10 s | 0,65 s / 0,02 s |

## Limite

- Un post care accelerează piesele cu 2-3% (unele o fac) mută frecvențele și scade scorul. Netestat.
- Cu toate cele ~900 de posturi pornesc ~900 de procese ffmpeg la fiecare 30 s, cu ~40 Mbps de trafic (o treime din timp pe fiecare stream). Pe laptop rămâi la câteva sute.
- O piesă ascultată 10 s din 30 poate fi ratată doar dacă toate mostrele ei cad pe vorbă sau reclame. La o piesă de 3 minute sunt ~6 mostre.

## Amprentele din repo

`amprente/amprente.json` (piesele) și `amprente/amprente.npz` (533.929 hash-uri) conțin cele 20 de piese deja amprentate; imaginile lor sunt în `static/fp/`. Nu conțin audio: din hash-uri nu se poate reface sunetul. Pe un laptop nou, prima pornire a lui `monitor.py` le importă singură în baza locală. După ce adaugi piese: `python fp.py export`, apoi commit.
