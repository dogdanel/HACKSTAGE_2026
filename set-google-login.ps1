# Pune clientul Google OAuth ("Web application") pe Railway (GOOGLE_OAUTH_CLIENT, serviciul monitor), ca butonul
# "Conecteaza-te cu Google" sa mearga pe server. Cand te conectezi ca administrator (dupa /admin), serverul pastreaza
# login-ul si ia cu el detaliile clipurilor YouTube (vizualizari, like-uri), fara cheie API.
# Rulare, din radacina repo-ului:  powershell -ExecutionPolicy Bypass -File .\set-google-login.ps1 [-File cale\client_secret_....json]
# Fara -File ia cel mai nou client_secret_*.json din Downloads. Fisierul ajunge la Railway prin stdin: secretul nu
# apare pe ecran, in git, in istoricul comenzilor sau pe linia de comanda a vreunui proces.
param(
    [string]$File = "",
    [string]$Service = "monitor",
    [string]$Environment = "production",
    [string]$Url = "https://monitor-production-aff4c128.up.railway.app"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

$RW = (Get-Command "railway.cmd" -ErrorAction SilentlyContinue).Source
if (-not $RW) { $RW = (Get-Command "railway" -ErrorAction SilentlyContinue).Source }
function rw {
    # $input: ce vine prin pipe (fisierul, pentru --stdin) merge mai departe la railway
    if ($RW) { $input | & $RW @args } else { $input | & npx.cmd --yes '@railway/cli' @args }
}
rw whoami *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "Intai: railway login" -ForegroundColor Yellow; exit 1 }
rw status *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "Folderul nu e legat de proiect. Ruleaza o data: railway link --project play-prints-hub --service $Service --environment $Environment" -ForegroundColor Yellow; exit 1 }

# 1. fisierul clientului
if (-not $File) {
    $dl = Join-Path $env:USERPROFILE "Downloads"
    $f = Get-ChildItem $dl -Filter "client_secret_*.json" -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $f) { Write-Host "Nu gasesc client_secret_*.json in $dl. Da calea cu -File." -ForegroundColor Red; exit 1 }
    $File = $f.FullName
}
$raw = Get-Content -Raw -Encoding UTF8 $File
try { $cfg = $raw | ConvertFrom-Json } catch { Write-Host "$File nu e JSON valid." -ForegroundColor Red; exit 1 }
if (-not $cfg.web) {
    Write-Host "$File nu e un client 'Web application' (are '$(($cfg.PSObject.Properties | Select-Object -First 1).Name)')." -ForegroundColor Red
    Write-Host "In Google Cloud Console: Credentials > Create credentials > OAuth client ID > Web application." -ForegroundColor Red; exit 1
}
$redirect = "$Url/oauth2callback"
if ($cfg.web.redirect_uris -notcontains $redirect) {
    Write-Host "Clientul nu are adresa $redirect la Authorized redirect URIs. Adaug-o in Google Cloud Console, descarca din nou JSON-ul." -ForegroundColor Red; exit 1
}
Write-Host "Client Web din proiectul $($cfg.web.project_id), cu adresa serverului. Il pun pe Railway..."

# 2. pe Railway, prin stdin (o singura linie); Railway reporneste serviciul
($raw -replace "\r?\n", "") | rw variable set GOOGLE_OAUTH_CLIENT --stdin --service $Service --environment $Environment | Out-Null
$code = $LASTEXITCODE
$raw = $null; $cfg = $null
if ($code -ne 0) { Write-Host "railway nu a putut seta GOOGLE_OAUTH_CLIENT (cod $code)." -ForegroundColor Red; exit 1 }
Write-Host "GOOGLE_OAUTH_CLIENT e pe Railway. Astept repornirea serviciului (1-3 minute)..."

# 3. verific ca /login trimite acum la Google (inainte trimitea inapoi cu "Deschide pagina pe localhost")
$deadline = (Get-Date).AddMinutes(6)
Start-Sleep -Seconds 60
while ((Get-Date) -lt $deadline) {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -MaximumRedirection 0 -TimeoutSec 20 -Uri "$Url/login" -ErrorAction SilentlyContinue
    } catch { $r = $_.Exception.Response }
    $loc = if ($r.Headers) { "$($r.Headers['Location'])" } else { "" }
    if ($loc -like "https://accounts.google.com/*") {
        Write-Host "Gata: login-ul Google merge pe server." -ForegroundColor Green
        Write-Host "Pentru detaliile YouTube: deschide $Url/admin (parola panoului), apoi 'Conecteaza-te cu Google' cu un cont adaugat la Test users." -ForegroundColor Green
        exit 0
    }
    Start-Sleep -Seconds 20
}
Write-Host "Variabila e setata, dar /login inca nu trimite la Google. Verifica in Railway ca deploy-ul s-a terminat." -ForegroundColor Yellow
exit 2
