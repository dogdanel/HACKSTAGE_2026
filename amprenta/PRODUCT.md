# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

Două publicuri, cu același ecran:

- **Echipa unui label** (promo, A&R), de exemplu Global Records, care urmărește pe radio piesele mai multor artiști din catalog. Deschide ecranul ca să vadă ce a prins radioul azi și ce piesă urcă sau coboară.
- **Artistul și managerul lui**, care urmăresc doar piesele proprii: pe ce posturi a rulat piesa, de câte ori și dacă difuzările cresc.

Jobul comun este să afle unde și cât rulează o piesă la radio și încotro merge, fără să aștepte un raport.

## Product Purpose

Amprenta face amprenta audio a unei piese, ascultă posturile de radio online din România (câte 10 s la fiecare 30 s pe fiecare post) și recunoaște piesa când e difuzată. Pentru fiecare piesă arată posturile care au difuzat-o, ordonate după numărul de difuzări, seria în timp și trendul față de perioada anterioară.

Succesul înseamnă că o difuzare reală apare pe ecran în câteva minute, cu postul, ora și secunda din piesă, iar trendul spune corect dacă o piesă crește sau scade.

Este un modul al hub-ului pentru artiști construit la HACKSTAGE 2026 (12-13 dec 2026, București). Celelalte module sunt în README-ul din rădăcina repo-ului și nu sunt descrise aici.

## Positioning

Media Forest publică airplay-ul din România în rapoarte săptămânale, pe panelul lui de posturi. Amprenta se diferențiază prin trei lucruri confirmate:

- **Live:** difuzarea apare în câteva minute de la emitere.
- **Toate posturile online:** lista vine de la radio-browser.info (935 de posturi RO pe 12 dec 2026), inclusiv posturi locale și de nișă.
- **Trend pe piesă și pe post:** creștere sau scădere și clasamentul posturilor pentru fiecare piesă, în orice perioadă (azi, 24 h, 7 zile, 30 zile, o zi aleasă).

## Operating Context

- Ecranul rulează local (`python monitor.py`, http://localhost:8040) și e folosit în demo-ul pentru juriul HACKSTAGE, proiectat pe ecran.
- O piesă se adaugă cu linkul ei de YouTube, artist și titlu. Audio-ul se descarcă, se amprentează și se șterge.
- Piesele de pornire sunt primele 5 din topul de radio Media Forest „Romanian Songs”, săptămâna 49 (30 nov-6 dec 2026).
- Statisticile pe zile și săptămâni există doar pentru perioada în care monitorul a rulat.

## Capabilities and Constraints

- Recunoaștere prin amprentă de tip constelație (vârfuri din spectrogramă legate în perechi, metoda Wang 2003), doar cu numpy și ffmpeg.
- O difuzare se numără o singură dată dacă aceeași piesă e detectată pe același post în 5 minute.
- Trendul compară perioada cu cea de aceeași lungime dinainte: „în creștere” de la +20%, „în scădere” de la -20%, „nou” dacă înainte n-a rulat.
- Cu toate cele ~935 de posturi deodată, laptopul nu ține pasul; implicit se ascultă primele 60 după popularitate.
- Repo-ul e public: audio-ul și baza de date nu intră în git.
- Termeni folosiți pe ecran: piesă, post, difuzare, amprentă, mostră.
- Nedecis: dacă produsul rămâne local sau devine un serviciu găzduit; prețul; cine îl operează după hackathon.

## Evidence on Hand

- Difuzări reale prinse pe 12 dec 2026: „Oare m-ai iubi” (Irina Rimes x The Motans) pe Radio Impuls Cluj la 10:46 și „M-am trezit aici” (Andia) pe DIGI FM la 10:47. Pozițiile în piesă vin din detector și nu au fost confirmate prin ascultare.
- Test pe audio real de pe Kiss FM: o mostră de 10 s comprimată mp3 32k, filtrată și cu zgomot a fost găsită exact la secunda 40, scor 151; o mostră de pe alt post a luat scor 1 (respinsă). Detalii în `README.md`.
- Imaginile amprentelor pieselor (`static/fp/`, generate local).
- Nu există: clienți, parteneriat cu un label, o rată de recunoaștere măsurată pe zile întregi de radio, comparație cifrică cu Media Forest. Nu se inventează.

## Product Principles

1. O difuzare afișată trebuie să fie una reală: fără date demonstrative amestecate cu cele măsurate.
2. Fiecare cifră spune față de ce e comparată (perioada anterioară de aceeași lungime).
3. Piesa este obiectul central: totul se deschide de la o piesă spre posturi și timp.
4. Ce nu putem verifica (de exemplu acuratețea pe posturi care accelerează piesele) se spune, nu se ascunde.

## Accessibility & Inclusion

Nicio cerință specifică stabilită. Interfața e în română și respectă mișcarea redusă cerută de sistem.
