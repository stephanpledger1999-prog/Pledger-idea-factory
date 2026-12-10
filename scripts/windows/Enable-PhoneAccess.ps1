# Lets your own phone (or other devices signed in to YOUR Tailscale account) open the
# Idea Factory command center, without putting it on the public internet.
#
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Enable-PhoneAccess.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Enable-PhoneAccess.ps1 -Off
#
# How it works: `tailscale serve` gives this PC a private HTTPS address
# (https://<pc-name>.<tailnet>.ts.net) that only devices in your tailnet can reach, and
# forwards it to the app on 127.0.0.1. The app still listens on this computer only; it
# answers for that one extra name because FACTORY_ALLOWED_HOSTS says so.
#
# The app has no sign-in yet: every device in the tailnet that can reach this PC gets full
# use of it. Keep the tailnet to your own devices (do not invite users or share this PC),
# or restrict it with Tailscale access rules. Never use `tailscale funnel` for this app:
# Funnel would publish it to the whole internet.
#
# This script owns this PC's HTTPS Serve listener (port 443): it refuses to start if
# something else is already served there, and -Off turns that listener off.
#
# Needs: Tailscale installed and signed in on this PC and on the phone (same account).
# Restart the app afterwards (close its window, then use the desktop shortcut).

param(
    [int]$Port = 8766,
    [switch]$Off
)

$ErrorActionPreference = "Stop"
$EnvName = "FACTORY_ALLOWED_HOSTS"

function Find-Tailscale {
    $cmd = Get-Command tailscale -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $default = Join-Path $env:ProgramFiles "Tailscale\tailscale.exe"
    if (Test-Path $default) { return $default }
    throw "Tailscale is not installed. Get it from https://tailscale.com/download/windows and sign in."
}

function Get-SavedHosts {
    $current = [Environment]::GetEnvironmentVariable($EnvName, "User")
    if (-not $current) { return @() }
    return @($current.Split(",") | ForEach-Object { $_.Trim().ToLowerInvariant() } | Where-Object { $_ })
}

function Save-Hosts([string[]]$hosts) {
    [Environment]::SetEnvironmentVariable($EnvName, (@($hosts) -join ","), "User")
}

# One run at a time, so the Serve listener and the saved host list never disagree.
$mutex = New-Object System.Threading.Mutex($false, "Local\PledgerIdeaFactoryPhoneAccess")
if (-not $mutex.WaitOne([TimeSpan]::FromSeconds(30))) { throw "Another phone-access change is running; try again." }
try {
    $ts = Find-Tailscale
    $status = $null
    try { $status = & $ts status --json 2>$null | ConvertFrom-Json } catch { $status = $null }
    $name = $null
    if ($status -and $status.Self -and $status.Self.DNSName) {
        $name = $status.Self.DNSName.TrimEnd(".").ToLowerInvariant()
    }

    if ($Off) {
        # Works even when Tailscale is signed out: the app stops answering for any
        # Tailscale name first, then the listener is turned off.
        Save-Hosts (Get-SavedHosts | Where-Object { $_ -ne $name -and -not $_.EndsWith(".ts.net") })
        & $ts serve --https=443 off
        if ($LASTEXITCODE -ne 0) {
            throw "The app no longer accepts the Tailscale name, but 'tailscale serve --https=443 off' failed; run it again once Tailscale is running."
        }
        Write-Host "Phone access is off. Restart the app to apply it." -ForegroundColor Yellow
        return
    }

    if (-not $status -or $status.BackendState -ne "Running") {
        throw "Tailscale is installed but not connected. Open Tailscale from the tray and sign in."
    }
    if (-not $name) { throw "Tailscale did not report a name for this PC. Turn on MagicDNS in the Tailscale admin console." }

    # Refuse to take over an HTTPS listener that serves something else.
    $serve = ""
    try { $serve = & $ts serve status --json 2>$null | Out-String } catch { $serve = "" }
    $target = "127.0.0.1:$Port"
    if ($serve -match '"Proxy"' -and $serve -notmatch [regex]::Escape($target) -and $serve -notmatch "localhost:$Port") {
        throw "Tailscale Serve on this PC already serves something else. Run 'tailscale serve status' and free port 443 first."
    }

    # Serve the app privately over HTTPS on this PC's tailnet name (in the background, kept
    # across restarts). If HTTPS certificates are not enabled for the tailnet yet, Tailscale
    # prints a link to turn them on; open it, then run this script again.
    & $ts serve --bg --yes $Port
    if ($LASTEXITCODE -ne 0) { throw "tailscale serve failed; see the message above." }

    $hosts = @(Get-SavedHosts)
    if ($hosts -notcontains $name) { $hosts += $name }
    Save-Hosts $hosts

    Write-Host ""
    Write-Host "Phone access is on." -ForegroundColor Green
    Write-Host "1. Restart the app: close the 'Pledger Idea Factory' window, then use the desktop shortcut."
    Write-Host "2. On your iPhone, with Tailscale connected, open:  https://$name/"
    Write-Host "Every device in your tailnet can use the app (no sign-in yet). Turn it off with -Off."
}
finally {
    $mutex.ReleaseMutex()
    $mutex.Dispose()
}
