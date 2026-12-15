# Vibe2 on Windows.
#
#   vibe2.bat             set up (asks first) and start the Studio
#   vibe2.bat setup       check and install only what is missing
#   vibe2.bat check       report only
#   vibe2.bat start       start the Studio
#   vibe2.bat icon        add a Vibe2 Studio shortcut to your desktop
#
# Vibe2's scripts use POSIX file locks, so on Windows they run inside WSL (Windows Subsystem
# for Linux). This script checks for WSL, offers to install it (with your yes), then runs
# vibe2.sh inside WSL, which checks and installs Vibe2's own needs. It never changes anything
# you already have without asking.
param([Parameter(ValueFromRemainingArguments = $true)] [string[]] $Rest)
$ErrorActionPreference = 'Stop'
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$Command = if ($Rest) { $Rest[0] } else { '' }

function Ask($question) {
  $reply = Read-Host "$question [y/N]"
  return $reply -match '^[Yy]'
}

function Test-Wsl {
  if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { return $false }
  $distros = (& wsl.exe --list --quiet 2>$null) -replace "`0", '' | Where-Object { $_.Trim() }
  return [bool]$distros
}

if ($Command -eq 'icon') {
  $desktop = [Environment]::GetFolderPath('Desktop')
  $link = Join-Path $desktop 'Vibe2 Studio.lnk'
  $shell = New-Object -ComObject WScript.Shell
  $shortcut = $shell.CreateShortcut($link)
  $shortcut.TargetPath = Join-Path $Here 'vibe2.bat'
  $shortcut.Arguments = 'start'
  $shortcut.WorkingDirectory = $Here
  $shortcut.Description = 'Start the Vibe2 Studio'
  $shortcut.Save()
  Write-Host "Added 'Vibe2 Studio' to your desktop: $link"
  exit 0
}

Write-Host "Vibe2 setup check (Windows $([Environment]::OSVersion.Version))"
if (-not (Test-Wsl)) {
  Write-Host "  x WSL with a Linux distribution is not installed. Vibe2 needs it on Windows."
  Write-Host "    Installing runs: wsl --install -d Ubuntu  (needs administrator rights and usually a restart)."
  if ($Command -ne 'check' -and (Ask 'Install WSL with Ubuntu now?')) {
    Start-Process wsl.exe -ArgumentList '--install', '-d', 'Ubuntu' -Verb RunAs -Wait
    Write-Host "When WSL has finished (restart if Windows asks, and create your Linux user), run vibe2.bat again."
  } else {
    Write-Host "    Skipped. See https://learn.microsoft.com/windows/wsl/install"
  }
  exit 1
}
Write-Host "  ok WSL"

# Run vibe2.sh inside WSL on this same folder. WSL forwards 127.0.0.1, so the Studio opens in
# your Windows browser.
$linuxPath = (& wsl.exe wslpath -a ($Here -replace '\\', '/')).Trim()
& wsl.exe bash -lc "cd '$linuxPath' && bash ./vibe2.sh $($Rest -join ' ')"
exit $LASTEXITCODE
