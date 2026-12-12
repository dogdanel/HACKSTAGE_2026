# Amprenta: piesele tale la radio, live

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
