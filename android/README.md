# Amprenta Live (Android)

Telefonul de la stand (la noi: Romexpo) ascultă 12 s la fiecare 30 s cu microfonul și trimite sunetul la laptop. Laptopul (`amprenta/monitor.py`) recunoaște piesa și o pune în panou ca „Romexpo · Live”, cu punct pe hartă.

## Pornire

1. Laptopul, în același Wi-Fi cu telefonul:
   ```powershell
   $env:AMPRENTA_TOKEN = "alege-o-cheie"; python amprenta/monitor.py --host 0.0.0.0 --parallel 40
   ```
   Fără `AMPRENTA_TOKEN`, monitorul alege o cheie nouă la fiecare pornire și o afișează.
2. Aplicația: `powershell -File android/build.ps1` face `android/build/amprenta-live.apk` (doar cu Android SDK și JDK 17, fără Gradle).
3. Instalare pe telefon, una din două:
   - din browserul telefonului: `http://<IP-ul laptopului>:8040/app/amprenta-live.apk`;
   - prin cablu, cu depanarea USB pornită: `powershell -File android/build.ps1 -Install`.
4. În aplicație: adresa laptopului (`http://<IP>:8040`), locul (`Romexpo`), cheia, apoi **Pornește**. Ecranul rămâne aprins cât ascultă; telefonul ține la priză.

## Pornire automată după restart

Dacă ascultarea era pornită, după restartul telefonului aplicația se deschide singură (peste ecranul de blocare) și reia ascultarea. Android și MIUI cer, o singură dată, din setările telefonului:
- **Afișare peste alte aplicații** pentru Amprenta Live (fără ea, Android 10+ nu lasă aplicația să-și deschidă fereastra la pornire);
- pe Xiaomi (MIUI): **Pornire automată** activată pentru aplicație și „Fără restricții” la economisirea bateriei.

Prin cablu, legătura `adb reverse` se pierde la restart; `monitor.py` o reface singur la fiecare 30 s.

Microfonul merge doar cu aplicația pe ecran: pe Android 9+ o aplicație din fundal primește liniște în loc de sunet.

## Actualizare automată

După fiecare `build.ps1`, laptopul servește noua versiune la `/app/version` și `/app/amprenta-live.apk`. Aplicația verifică la pornire și apoi la fiecare ~5 minute; când găsește o versiune nouă o descarcă și deschide instalarea. Android cere ca cineva să apese o dată **Instalează** (o aplicație obișnuită nu se poate instala singură). După instalare, ascultarea pornește din nou singură.

Actualizarea merge doar dacă APK-ul e semnat cu aceeași cheie: `android/build/debug.keystore`, făcută la primul build pe laptopul ăsta și ținută în afara git-ului. Un build de pe alt calculator are altă cheie și telefonul îl refuză (atunci: dezinstalezi și instalezi din nou).

## Locuri noi

Un loc nou apare pe hartă după ce îi adaugi coordonatele în `amprenta/locuri.py` (`LOCATII`). Fără ele, difuzările se numără, dar locul e listat sub hartă.

## Limite

- Microfonul prinde și zgomotul sălii; amprenta suportă zgomot, dar o piesă dată încet sub voci poate scăpa.
- Doar Android 4.4 sau mai nou. Testat pe server cu o mostră simulată; pe telefon încă netestat.
