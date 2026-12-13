# Pune cheia YouTube Data API v3 pe Railway (YT_API_KEY, serviciul monitor), ca panoul sa arate vizualizarile si
# like-urile clipurilor: YouTube blocheaza yt-dlp pe serverele Railway ("Sign in to confirm you're not a bot").
# Rulare, din radacina repo-ului:  powershell -ExecutionPolicy Bypass -File .\set-youtube-key.ps1
# Cheia se scrie ascuns in terminal si ajunge la Railway prin stdin: nu apare pe ecran, in fisiere, in git,
# in istoricul comenzilor sau pe linia de comanda a vreunui proces.
# Cheia o faci in Google Cloud Console: APIs & Services > Library > "YouTube Data API v3" > Enable, apoi
# Credentials > Create credentials > API key > Restrict key > API restrictions: doar YouTube Data API v3.
param(
    [string]$Service = "monitor",
    [string]$Environment = "production",
    [string]$Url = "https://monitor-production-aff4c128.up.railway.app",
    [string]$TestVideo = "CqnhdBrzbCY"   # un clip din panou (Irina Rimes x The Motans - Oare m-ai iubi)
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# railway: instalat global daca exista, altfel prin npx (contul e in %USERPROFILE%\.railway, deci logarea ramane)
$RW = (Get-Command "railway.cmd" -ErrorAction SilentlyContinue).Source
if (-not $RW) { $RW = (Get-Command "railway" -ErrorAction SilentlyContinue).Source }
function rw {
    # $input: ce vine prin pipe (cheia, pentru --stdin) merge mai departe la railway
    if ($RW) { $input | & $RW @args } else { $input | & npx.cmd --yes '@railway/cli' @args }
}

rw whoami *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "Intai: railway login" -ForegroundColor Yellow; exit 1 }
rw status *> $null
if ($LASTEXITCODE -ne 0) { Write-Host "Folderul nu e legat de proiect. Ruleaza o data: railway link --project play-prints-hub --service $Service --environment $Environment" -ForegroundColor Yellow; exit 1 }

# 1. cheia, ascuns
$s = Read-Host "Cheia YouTube Data API v3 (incepe cu AIza)" -AsSecureString
$bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
try { $key = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr).Trim() }
finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr) }
if ($key -notmatch '^AIza[0-9A-Za-z_-]{35}$') {
    Write-Host "Nu arata ca o cheie API Google (AIza + 35 de caractere). Nimic nu s-a schimbat." -ForegroundColor Red; exit 1
}

# 2. o verific direct la Google, inainte sa ajunga pe server (1 unitate din cele 10.000 gratuite pe zi)
try {
    $r = Invoke-RestMethod -TimeoutSec 20 -Uri ("https://www.googleapis.com/youtube/v3/videos?part=statistics&id=$TestVideo&key=" + [uri]::EscapeDataString($key))
} catch {
    $msg = $_.ErrorDetails.Message   # PowerShell 7; in 5.1 e gol si corpul raspunsului se citeste din stream
    if (-not $msg -and $_.Exception.Response) {
        try { $msg = (New-Object IO.StreamReader($_.Exception.Response.GetResponseStream())).ReadToEnd() } catch {}
    }
    try { $msg = ($msg | ConvertFrom-Json).error.message } catch {}
    if (-not $msg) { $msg = $_.Exception.Message }
    Write-Host "Google refuza cheia: $msg" -ForegroundColor Red
    Write-Host "Verifica: YouTube Data API v3 e Enabled in proiect, iar restrictiile cheii permit acest API. Nimic nu s-a schimbat." -ForegroundColor Red
    exit 1
}
if (-not $r.items) { Write-Host "Cheia merge, dar clipul de test $TestVideo nu exista. Continui." -ForegroundColor Yellow }
else { Write-Host ("Cheia merge: clipul de test are {0:N0} vizualizari." -f [int64]$r.items[0].statistics.viewCount) -ForegroundColor Green }

# 3. pe Railway, prin stdin; Railway reporneste serviciul cu variabila noua
$key | rw variable set YT_API_KEY --stdin --service $Service --environment $Environment | Out-Null
$code = $LASTEXITCODE
$key = $null; $s.Dispose()
if ($code -ne 0) { Write-Host "railway nu a putut seta YT_API_KEY (cod $code)." -ForegroundColor Red; exit 1 }
Write-Host "YT_API_KEY e pe Railway. Astept repornirea serviciului (1-3 minute)..."

# 4. verific pe serverul live ca detaliile vin din API (repornirea sterge si cache-ul vechi cu eroarea)
$deadline = (Get-Date).AddMinutes(6)
Start-Sleep -Seconds 60
while ((Get-Date) -lt $deadline) {
    try {
        $info = Invoke-RestMethod -TimeoutSec 30 -Uri "$Url/api/ytinfo?url=https://www.youtube.com/watch?v=$TestVideo"
        if ($null -ne $info.views) {
            Write-Host ("Gata: panoul arata '{0} - {1}': {2:N0} vizualizari, {3} like-uri." -f $info.artist, $info.title, [int64]$info.views, $(if ($null -ne $info.likes) { "{0:N0}" -f [int64]$info.likes } else { "ascunse" })) -ForegroundColor Green
            exit 0
        }
    } catch {}
    Start-Sleep -Seconds 20
}
Write-Host "Variabila e setata, dar serverul inca nu raspunde cu detalii. Verifica in Railway ca deploy-ul s-a terminat, apoi deschide $Url" -ForegroundColor Yellow
exit 2
