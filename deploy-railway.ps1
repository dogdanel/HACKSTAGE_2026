# Urca monitorul Play Prints Hub (amprenta/monitor.py) pe Railway.
# Rulare, din radacina repo-ului:  powershell -ExecutionPolicy Bypass -File .\deploy-railway.ps1
# Parola panoului si cheia telefoanelor se scriu in terminal; nu ajung in fisiere, in git sau in istoricul comenzilor.
$ErrorActionPreference = "Continue"   # erorile comenzilor railway le verific dupa codul de iesire
Set-Location $PSScriptRoot
$Project = "play-prints-hub"
$Service = "monitor"

# railway: instalat global daca exista, altfel prin npx (contul e in %USERPROFILE%\.railway, deci logarea ramane)
$RW = (Get-Command "railway.cmd" -ErrorAction SilentlyContinue).Source
if (-not $RW) {
    if (-not (Get-Command "npx.cmd" -ErrorAction SilentlyContinue)) { throw "Lipsesc railway si npx. Instaleaza Node.js sau: npm i -g @railway/cli" }
    Write-Host "railway nu e instalat in acest terminal: il rulez prin npx (prima data dureaza putin)"
}
function rw {
    if ($RW) { & $RW @args } else { & npx.cmd --yes '@railway/cli' @args }
}

function Invoke-Railway {
    rw @args
    if ($LASTEXITCODE -ne 0) { throw "railway $($args -join ' ') a esuat (cod $LASTEXITCODE)" }
}

function Read-Secret($prompt) {
    $s = Read-Host $prompt -AsSecureString
    $p = [Runtime.InteropServices.Marshal]::PtrToStringBSTR([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
    if (-not $p) { throw "Valoare goala: $prompt" }
    if ($p.Contains('"')) { throw "Fara ghilimele in valoare (PowerShell 5.1 le strica la trimitere)" }
    return $p
}

function Set-RailwaySecret($key, $value) {
    # pe linia de comanda a procesului railway, doar cat ruleaza; nu ajunge in istoricul PowerShell
    rw variable set "$key=$value" --service $Service --skip-deploys | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "nu am putut seta $key" }
}

rw whoami | Out-Null
if ($LASTEXITCODE -ne 0) { Write-Host "Intai: railway login"; exit 1 }

$admin = Read-Secret "Parola panoului (AMPRENTA_ADMIN)"
$token = Read-Secret "Cheia telefoanelor (AMPRENTA_TOKEN, aceeasi ca in Amprenta Live)"

# 1. proiectul si serviciul (o singura data; la o rulare noua se refolosesc)
rw status 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Creez proiectul $Project..."
    Invoke-Railway init --name $Project
}
$services = (rw service list 2>$null) -join "`n"
if ($services -notmatch "\b$Service\b") {
    Write-Host "Creez serviciul $Service..."
    Invoke-Railway add --service $Service
}
Invoke-Railway service link $Service

# 2. variabilele (secretele prin stdin) si volumul pentru date
Set-RailwaySecret "AMPRENTA_ADMIN" $admin
Set-RailwaySecret "AMPRENTA_TOKEN" $token
Invoke-Railway variable set "PARALLEL=60" --service $Service --skip-deploys
$admin = $null; $token = $null

$volumes = (rw volume list 2>$null) -join "`n"
if ($volumes -notmatch "/app/amprenta/data") {
    Write-Host "Adaug volumul pe /app/amprenta/data..."
    Invoke-Railway volume add --mount-path /app/amprenta/data
}

# 3. urcarea (fisierele din .gitignore nu pleaca: baza locala, media, cheia de semnare, client_secret.json)
Write-Host "Urc codul si construiesc imaginea (cateva minute)..."
Invoke-Railway up --service $Service --detach

# 4. adresa publica
$out = (rw domain --service $Service 2>&1) -join "`n"
Write-Host $out
$m = [regex]::Match($out, "https://[\w.-]+\.up\.railway\.app")
if (-not $m.Success) {
    Write-Host "Nu am gasit adresa in raspuns. O vezi in Railway: serviciul $Service, Settings, Networking."
    exit 0
}
$url = $m.Value
Write-Host "Panoul: $url  (verificare: $url/health)"
Write-Host "In Railway mai seteaza: Settings, Deploy, Healthcheck Path = /health"

# 5. adresa ramane intr-un fisier ignorat de git, ca pagina de pe Vercel sa fie legata de panou
Set-Content -Path (Join-Path $PSScriptRoot ".railway-url") -Value $url -Encoding ASCII
Write-Host "Gata. Pe telefoane, la adrese: $url"
