# Prezentare video: Hub pentru artiști (HACKSTAGE 2026)

Durată țintă: 2:30 – 3:00. Voce: Piper `ro_RO-mihai-medium` (de înlocuit cu Higgsfield).
Textul de voce e scris pentru citire automată: cifrele sunt în litere, fără abrevieri.
Fiecare scenă are un fișier de voce `voce/NN.wav` și o filmare `filmare/NN.mp4`; montajul le potrivește ca durată.

---

## 01. Problema (0:00 – 0:15)

**Imagine:** titlul „Hub pentru artiști” pe negru, apoi panoul Amprenta, cu harta României.

**Voce:**
Un artist lansează o piesă. Din acel moment are nevoie de clipuri pentru TikTok, vrea să știe unde se aude piesa și ce spun fanii despre ea. Azi asta înseamnă trei echipe și zece aplicații. Noi am făcut un singur loc pentru toate.

## 02. Studio de conținut: hook-ul (0:15 – 0:40)

**Imagine:** forma de undă a piesei, cu fereastra de cincisprezece secunde a hook-ului evidențiată; apoi clipul vertical 9:16.

**Voce:**
Prima parte e studioul de conținut. Îi dai piesa, iar programul găsește singur refrenul care prinde. Se uită la trei lucruri: cât de tare e momentul, cât de dese sunt loviturile și cât de des revine aceeași melodie în piesă. Taie cincisprezece secunde pe bătaie și face din ele clipul vertical pentru TikTok și Reels, cu fața artistului urmărită în cadru.

## 03. Studio: variante și descrieri (0:40 – 0:55)

**Imagine:** lista de fișiere din `studio/output/<piesă>/`: hook sped up, slowed reverb, canvas, carusel, descrieri.

**Voce:**
Din același hook ies variantele sped up și slowed, bucla de opt secunde pentru Spotify Canvas și clipul vertical, toate la volumul cerut de platformele de streaming. Dacă îi dai coperta și versurile, face și caruselul de imagini și descrierile scrise în stilul artistului, cu Claude.

## 04. Amprenta: unde se aude piesa (0:55 – 1:25)

**Imagine:** panoul Amprenta filmat live: lista de difuzări care apare, clic pe o piesă, harta cu posturile, trendul.

**Voce:**
A doua parte răspunde la întrebarea pe care o pune orice artist: unde mi se aude piesa? Ascultăm continuu nouă sute douăzeci și două de posturi de radio online din România și zece canale de televiziune muzicale. Când o piesă de-a noastră intră în eter, apare aici, cu postul, ora și secunda din piesă. Harta arată unde s-a auzit, iar raportul se exportă cu un clic.

## 05. Cum funcționează amprenta (1:25 – 1:50)

**Imagine:** imaginea amprentei unei piese (spectrograma cu punctele aurii), apoi o mostră de zece secunde care se potrivește.

**Voce:**
Fiecare piesă primește o amprentă audio. Transformăm sunetul într-o imagine a frecvențelor, păstrăm doar vârfurile cele mai puternice și legăm vârfurile în perechi. Fiecare pereche devine un cod. Din zece secunde de radio, cu zgomot și compresie, codurile se potrivesc cu piesa și ne spun exact secunda. O difuzare se numără o singură dată, chiar dacă o auzim de mai multe ori.

## 06. Amprenta Live: telefonul din sală (1:50 – 2:15)

**Imagine:** telefonul vechi cu aplicația Amprenta Live: „Ascult…”, apoi „Trimit…”; în panou apare „Romexpo · Live”.

**Voce:**
Și pentru că muzica se aude și în săli, nu doar la radio, am transformat un telefon vechi într-un senzor. Aplicația ascultă douăsprezece secunde la fiecare jumătate de minut și trimite sunetul la laptop. Aici, la Romexpo, a recunoscut piesele care se cântau în sală. Pornește singură după restart și se actualizează singură.

## 07. Fan Pulse: ce spun fanii (2:15 – 2:35)

**Imagine:** rezultatul Fan Pulse pentru un videoclip: procent pozitiv, momentele cu cele mai multe comentarii, criticile.

**Voce:**
A treia parte ascultă fanii. Fan Pulse citește comentariile de pe YouTube, găsește momentele din videoclip pe care oamenii le citează și separă laudele de critici. Artistul vede în câteva secunde ce fragment merită împins în clipuri.

## 08. Încheiere (2:35 – 2:50)

**Imagine:** cele trei module unul lângă altul, apoi titlul.

**Voce:**
Clipurile, difuzările și fanii, legate în jurul aceleiași piese. Așa arată primul pas spre un hub în care artistul își vede toată cariera într-un singur loc.

---

## Ce trebuie verificat înainte de montaj
- Scena 02–03: clipul vertical vine din Studio (branch-ul lui Bogdan). Pe Windows rulăm `python run.py`, nu `studio.sh`.
- Scena 06: filmarea telefonului cere cablul USB sau adb prin Wi-Fi.
- Scena 07: Fan Pulse rulează din linia de comandă fără login Google (`python fanpulse.py <link>`).
- Nicio afirmație din voce nu promite ce nu există încă (TikTok, Spotify, smart link nu sunt în cod).
