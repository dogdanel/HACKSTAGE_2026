# Pune cheile aplicatiei TikTok (TIKTOK_CLIENT_KEY, TIKTOK_CLIENT_SECRET) pe Railway, serviciul monitor, ca
# Lansare -> "Conecteaza TikTok" sa mearga si clipurile din Studio sa ajunga ciorna in inboxul TikTok.
# Rulare, din radacina repo-ului:  powershell -ExecutionPolicy Bypass -File .\set-tiktok-keys.ps1
# Cheile se citesc ascuns si ajung la Railway prin stdin: nu apar pe ecran, in git, in istoricul comenzilor
# sau pe linia de comanda a vreunui proces. Inainte, scriptul le verifica direct la TikTok.
param(
    [string]$Service = "monitor",
    [string]$Environment = "production",
    [string]$Url = "https://monitor-production-aff4c128.up.railway.app"
)
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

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

function Read-Secret($prompt) {
    $s = Read-Host $prompt -AsSecureString
    $b = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
    try { return ([Runtime.InteropServices.Marshal]::PtrToStringBSTR($b)).Trim() }
    finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($b) }
}

Write-Host "Din developers.tiktok.com -> Manage apps -> aplicatia ta -> App details (Client key si Client secret)."
$key = Read-Secret "Client key"
$secret = Read-Secret "Client secret"
if ($key.Length -lt 10 -or $secret.Length -lt 20 -or $key -match "\s" -or $secret -match "\s") {
    Write-Host "Cheile nu arata bine (prea scurte sau cu spatii). Nimic nu s-a schimbat." -ForegroundColor Red; exit 1
}

# 1. verific perechea la TikTok: un token de aplicatie (client_credentials) iese doar cu cheile corecte
try {
    $r = Invoke-RestMethod -Method Post -TimeoutSec 20 -Uri "https://open.tiktokapis.com/v2/oauth/token/" `
        -ContentType "application/x-www-form-urlencoded" `
        -Body @{ client_key = $key; client_secret = $secret; grant_type = "client_credentials" }
} catch {
    $r = $null
    $msg = $_.ErrorDetails.Message
    if (-not $msg -and $_.Exception.Response) {
        try { $msg = (New-Object IO.StreamReader($_.Exception.Response.GetResponseStream())).ReadToEnd() } catch {}
    }
    try { $j = $msg | ConvertFrom-Json; $msg = "$($j.error) $($j.error_description)" } catch {}
    if (-not $msg) { $msg = $_.Exception.Message }
    Write-Host "TikTok refuza cheile: $msg. Nimic nu s-a schimbat." -ForegroundColor Red; exit 1
}
if (-not $r.access_token) {
    Write-Host "TikTok refuza cheile: $($r.error) $($r.error_description). Nimic nu s-a schimbat." -ForegroundColor Red; exit 1
}
Write-Host "TikTok a acceptat cheile. Le pun pe Railway..."

# 2. pe Railway, prin stdin; prima fara redeploy, a doua reporneste serviciul o singura data
$key | rw variable set TIKTOK_CLIENT_KEY --stdin --skip-deploys --service $Service --environment $Environment | Out-Null
$c1 = $LASTEXITCODE
$secret | rw variable set TIKTOK_CLIENT_SECRET --stdin --service $Service --environment $Environment | Out-Null
$c2 = $LASTEXITCODE
$key = $null; $secret = $null; $r = $null
if ($c1 -ne 0 -or $c2 -ne 0) { Write-Host "railway nu a putut seta cheile (coduri $c1, $c2)." -ForegroundColor Red; exit 1 }
Write-Host "Cheile sunt pe Railway. Astept repornirea serviciului (1-3 minute)..."

# 3. verific ca panoul vede TikTok configurat
$deadline = (Get-Date).AddMinutes(6)
Start-Sleep -Seconds 60
while ((Get-Date) -lt $deadline) {
    try { $s = Invoke-RestMethod -TimeoutSec 20 -Uri "$Url/api/tiktok" } catch { $s = $null }
    if ($s -and $s.configured) {
        Write-Host "Gata: TikTok e configurat pe server." -ForegroundColor Green
        Write-Host "Acum in panou: conecteaza-te cu Google, apoi Lansare -> 'Conecteaza TikTok' cu contul artistului (pus la Sandbox -> Target users)." -ForegroundColor Green
        exit 0
    }
    Start-Sleep -Seconds 20
}
Write-Host "Cheile sunt setate, dar panoul inca nu vede TikTok configurat. Verifica in Railway ca deploy-ul s-a terminat." -ForegroundColor Yellow
exit 2
