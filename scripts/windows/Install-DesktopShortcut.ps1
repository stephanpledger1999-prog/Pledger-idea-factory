# Puts a "Pledger Idea Factory" shortcut on the desktop that starts the command center.
#   powershell -ExecutionPolicy Bypass -File scripts\windows\Install-DesktopShortcut.ps1

$ErrorActionPreference = "Stop"
$script = Join-Path $PSScriptRoot "Start-IdeaFactory.ps1"
$desktop = [Environment]::GetFolderPath("Desktop")
$link = Join-Path $desktop "Pledger Idea Factory.lnk"
$shell = New-Object -ComObject WScript.Shell
$s = $shell.CreateShortcut($link)
$s.TargetPath = "powershell.exe"
$s.Arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`""
$s.WorkingDirectory = Split-Path $script
$s.Description = "Pledger Idea Factory command center"
$s.IconLocation = "shell32.dll,43"
$s.Save()
Write-Host "Shortcut created: $link"
