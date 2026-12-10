# Starts the Idea Factory command center on this computer and opens it in the browser.
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Start-IdeaFactory.ps1
#
# It builds the interface the first time (and after an update), then runs the app on
# http://127.0.0.1:8766. Only this computer can reach it. Close the window to stop it.
# Needs: uv, Node.js (only to build the interface), and the Docker database running.

param(
    [int]$Port = 8766,
    [switch]$NoBrowser,
    [switch]$Rebuild
)

$ErrorActionPreference = "Stop"
$Repo = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$Factory = Join-Path $Repo "factory"
$Interface = Join-Path $Repo "interface"
$Host.UI.RawUI.WindowTitle = "Pledger Idea Factory"

Write-Host "Pledger Idea Factory command center" -ForegroundColor Yellow

# Database: use DATABASE_URL if set, otherwise the local Docker database.
if (-not $env:DATABASE_URL) {
    $pw = [Environment]::GetEnvironmentVariable("IDEA_FACTORY_DB_PASSWORD", "User")
    if (-not $pw) { $pw = $env:IDEA_FACTORY_DB_PASSWORD }
    if (-not $pw) { throw "Set DATABASE_URL or the IDEA_FACTORY_DB_PASSWORD user variable first." }
    $user = if ($env:IDEA_FACTORY_DB_USER) { $env:IDEA_FACTORY_DB_USER } else { "factory" }
    $name = if ($env:IDEA_FACTORY_DB_NAME) { $env:IDEA_FACTORY_DB_NAME } else { "idea_factory_dev" }
    $env:DATABASE_URL = "postgresql://${user}:$([uri]::EscapeDataString($pw))@127.0.0.1:54329/$name"
}
if (-not $env:FACTORY_ENV) { $env:FACTORY_ENV = "development" }
# Phone access (Enable-PhoneAccess.ps1): this PC's private Tailscale name, if set.
if (-not $env:FACTORY_ALLOWED_HOSTS) {
    $env:FACTORY_ALLOWED_HOSTS = [Environment]::GetEnvironmentVariable("FACTORY_ALLOWED_HOSTS", "User")
}
if (-not $env:FACTORY_ASSET_ROOT) { $env:FACTORY_ASSET_ROOT = Join-Path $Factory "assets" }

# Start the database container if Docker has it and it is stopped.
if (Get-Command docker -ErrorAction SilentlyContinue) {
    $state = docker inspect -f "{{.State.Running}}" idea-factory-db 2>$null
    if ($state -eq "false") {
        Write-Host "Starting the database container..."
        docker start idea-factory-db | Out-Null
        Start-Sleep -Seconds 3
    }
}

# Build the interface when it is missing, outdated, or -Rebuild is given.
$index = Join-Path $Interface "out\index.html"
$stamp = Join-Path $Interface "out\.built-from"
$head = (git -C $Repo rev-parse HEAD 2>$null)
$needBuild = $Rebuild -or -not (Test-Path $index) -or -not (Test-Path $stamp) -or ((Get-Content $stamp -ErrorAction SilentlyContinue) -ne $head)
if ($needBuild) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "Node.js is needed once to build the interface. Install the LTS version from nodejs.org, then run this again."
    }
    Write-Host "Building the interface (first run or after an update; takes about a minute)..."
    Push-Location $Interface
    try {
        npm ci --no-audit --no-fund --ignore-scripts
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed" }
        $env:NEXT_TELEMETRY_DISABLED = "1"
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "interface build failed" }
        Set-Content -Path $stamp -Value $head
    } finally { Pop-Location }
}

Push-Location $Factory
try {
    uv sync --locked | Out-Null
    $uvArgs = @("run", "python", "-m", "idea_factory.api", "--port", "$Port")
    if (-not $NoBrowser) { $uvArgs += "--open" }
    & uv @uvArgs
} finally { Pop-Location }
