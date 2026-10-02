param([switch]$NoBrowser, [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$launcherArgs = @((Join-Path $PSScriptRoot 'start_local.py'), '--port', $Port)
if ($NoBrowser) { $launcherArgs += '--no-browser' }
if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 @launcherArgs }
elseif (Get-Command python3 -ErrorAction SilentlyContinue) { & python3 @launcherArgs }
elseif (Get-Command python -ErrorAction SilentlyContinue) { & python @launcherArgs }
else { throw 'Install Python 3.11 or newer, then start again. Docker is not needed.' }
if ($LASTEXITCODE -ne 0) { throw "Local launcher failed (exit $LASTEXITCODE). See the error above." }
