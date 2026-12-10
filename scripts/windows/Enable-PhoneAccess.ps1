# Lets your own phone (or other devices signed in to YOUR Tailscale account) open the
# Idea Factory command center, without putting it on the public internet.
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Enable-PhoneAccess.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Enable-PhoneAccess.ps1 -Off
#
# How it works: `tailscale serve` gives this PC a private HTTPS address
# (https://<pc-name>.<tailnet>.ts.net) that only devices in your tailnet can reach, and
# forwards it to the app on 127.0.0.1. The app still listens on this computer only; it
# answers for that one extra name because FACTORY_ALLOWED_HOSTS says so. Never use
# `tailscale funnel` for this app: Funnel would publish it to the whole internet.
#
# Needs: Tailscale installed and signed in on this PC and on the phone (same account).
# Restart the app afterwards (close its window, then use the desktop shortcut).

param(
    [int]$Port = 8766,
    [switch]$Off
)

$ErrorActionPreference = "Stop"

function Find-Tailscale {
    $cmd = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $default = Join-Path $env:ProgramFiles "Tailscale\tailscale.exe"
    if (Test-Path $default) { return $default }
    throw "Tailscale is not installed. Get it from https://tailscale.com/download/windows and sign in."
}

$ts = Find-Tailscale
$status = & $ts status --json | ConvertFrom-Json
if ($status.BackendState -ne "Running") {
    throw "Tailscale is installed but not connected (state: $($status.BackendState)). Open Tailscale from the tray and sign in."
}
$name = ($status.Self.DNSName).TrimEnd(".").ToLowerInvariant()
if (-not $name) { throw "Tailscale did not report a name for this PC. Turn on MagicDNS in the Tailscale admin console." }

$current = [Environment]::GetEnvironmentVariable("FACTORY_ALLOWED_HOSTS", "User")
$hosts = @()
if ($current) { $hosts = $current.Split(",") | ForEach-Object { $_.Trim() } | Where-Object { $_ } }

if ($Off) {
    & $ts serve --https=443 off
    $hosts = $hosts | Where-Object { $_ -ne $name }
    [Environment]::SetEnvironmentVariable("FACTORY_ALLOWED_HOSTS", ($hosts -join ","), "User")
    Write-Host "Phone access is off. Restart the app to apply it." -ForegroundColor Yellow
    return
}

# Serve the app privately over HTTPS on this PC's tailnet name (runs in the background
# and survives restarts). If HTTPS certificates are not enabled for the tailnet yet,
# Tailscale prints a link to turn them on; open it, then run this script again.
& $ts serve --bg --yes $Port
if ($LASTEXITCODE -ne 0) { throw "tailscale serve failed; see the message above." }

if ($hosts -notcontains $name) { $hosts += $name }
[Environment]::SetEnvironmentVariable("FACTORY_ALLOWED_HOSTS", ($hosts -join ","), "User")

Write-Host ""
Write-Host "Phone access is on." -ForegroundColor Green
Write-Host "1. Restart the app: close the 'Pledger Idea Factory' window, then use the desktop shortcut."
Write-Host "2. On your iPhone, with Tailscale connected, open:  https://$name/"
Write-Host "   (Add it to your Home Screen from Safari's Share menu for an app icon.)"
Write-Host "Only devices signed in to your Tailscale account can open it. Turn it off with -Off."
