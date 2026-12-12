# Construieste android/build/amprenta-live.apk doar cu uneltele din Android SDK (fara Gradle).
# Cere: JDK 17+ in PATH, ANDROID_HOME cu platforms/android-36 si build-tools 36.x.
# Uz: powershell -File android\build.ps1   (adauga -Install ca sa-l puna si pe telefonul conectat prin USB)
param([switch]$Install)
$ErrorActionPreference = "Stop"
$here = $PSScriptRoot
$sdk = $env:ANDROID_HOME
$bt = Get-ChildItem "$sdk\build-tools" | Sort-Object Name | Select-Object -Last 1 -ExpandProperty FullName
$jar = "$sdk\platforms\android-36\android.jar"
$out = "$here\build"
Remove-Item -Recurse -Force "$out\classes", "$out\*.apk", "$out\classes.dex" -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$out\classes" | Out-Null

# ForEach-Object desface listele (ex. mai multe fisiere .java) in argumente separate
function Invoke-Tool { & $args[0] @($args | Select-Object -Skip 1 | ForEach-Object { $_ }); if ($LASTEXITCODE) { throw "esuat: $($args[0])" } }

# versionCode creste la fiecare build (minute de la 1970), ca telefonul sa stie ca e o versiune noua
$code = [int]([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() / 60)
# minSdk 19 = Android 4.4, ca sa mearga pe telefoane vechi; targetSdk 34 pastreaza bara de sus clasica
Invoke-Tool "$bt\aapt2.exe" link -o "$out\base.apk" --manifest "$here\AndroidManifest.xml" -I $jar `
    --min-sdk-version 19 --target-sdk-version 34 --version-code $code --version-name "1.$code"
Invoke-Tool javac --release 8 -encoding UTF-8 -nowarn -classpath $jar -d "$out\classes" (Get-ChildItem -Recurse "$here\src" -Filter *.java).FullName
Invoke-Tool jar cf "$out\classes.jar" -C "$out\classes" .   # d8.bat lipeste o lista de fisiere intr-un singur argument
Invoke-Tool "$bt\d8.bat" --min-api 19 --lib $jar --output $out "$out\classes.jar"
Push-Location $out
try { Invoke-Tool jar uf base.apk classes.dex } finally { Pop-Location }
Invoke-Tool "$bt\zipalign.exe" -f -p 4 "$out\base.apk" "$out\aligned.apk"

# cheie de test, facuta o singura data, locala (build/ e ignorat de git)
$ks = "$out\debug.keystore"
if (-not (Test-Path $ks)) {
    Invoke-Tool keytool -genkeypair -keystore $ks -storepass android -keypass android -alias debug `
        -keyalg RSA -keysize 2048 -validity 3650 -dname "CN=Amprenta Debug"
}
Invoke-Tool "$bt\apksigner.bat" sign --ks $ks --ks-pass pass:android --out "$out\amprenta-live.apk" "$out\aligned.apk"
Remove-Item "$out\base.apk", "$out\aligned.apk"
# monitor.py serveste fisierul asta si APK-ul la /app/version si /app/amprenta-live.apk
"{""code"": $code}" | Set-Content -Encoding ascii "$out\version.json"
Write-Host "Gata: $out\amprenta-live.apk (versiunea $code)"
if ($Install) { Invoke-Tool adb install -r "$out\amprenta-live.apk" }
