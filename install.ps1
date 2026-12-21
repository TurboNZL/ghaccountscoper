# Installs GitHub Accounts into the Windows 11 Start menu. Run install.bat, or pipe from irm.
# The script block keeps these settings out of your session when piped into iex.
& {
$ErrorActionPreference = 'Stop'

function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' +
                [Environment]::GetEnvironmentVariable('Path', 'User')
}

function Need($command, $id) {
    if (Get-Command $command -ErrorAction SilentlyContinue) { return }
    if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
        throw "$id is missing and winget is not available. Install it, then run this again."
    }
    if ((Read-Host "$id is missing. Install it now with winget? [y/N]") -notmatch '^[Yy]') {
        throw "$id is required. Install it, then run this again."
    }
    Write-Host 'Installing. Windows may open an admin prompt behind this window.'
    winget install --id $id -e --accept-source-agreements --accept-package-agreements
    Refresh-Path
    if (-not (Get-Command $command -ErrorAction SilentlyContinue)) {
        throw "$id was installed but '$command' was not found. Close this window and run install.bat again."
    }
}

Write-Host 'Checking for Git, GitHub CLI and Python...'
Need git Git.Git
Need gh GitHub.cli
# 'py' is the Python launcher; the bare 'python' on a fresh Windows is only a Store stub.
Need py Python.Python.3.13

$dest = Join-Path $env:LOCALAPPDATA 'gh-accounts'
New-Item -ItemType Directory -Force $dest | Out-Null
Write-Host 'Getting the app files...'
foreach ($f in 'app.py', 'core.py') {
    if ($PSScriptRoot -and (Test-Path "$PSScriptRoot\core.py")) {
        Copy-Item "$PSScriptRoot\$f" $dest -Force
    } else {
        Invoke-WebRequest -UseBasicParsing "https://raw.githubusercontent.com/TurboNZL/ghaccountscoper/main/$f" -OutFile "$dest\$f"
    }
}

Write-Host 'Creating the Python environment...'
py -3 -m venv "$dest\venv"
if ($LASTEXITCODE) { throw 'Could not create the Python environment.' }
Write-Host 'Downloading Qt (about 80 MB). This can take a few minutes...'
& "$dest\venv\Scripts\python.exe" -m pip install PySide6-Essentials
if ($LASTEXITCODE) { throw 'Could not install PySide6.' }

$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'GitHub Accounts.lnk'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$s.TargetPath = "$dest\venv\Scripts\pythonw.exe"
$s.Arguments = "`"$dest\app.py`""
$s.WorkingDirectory = $dest
$s.Save()
Write-Host "Installed. Look for 'GitHub Accounts' in the Start menu."
}
