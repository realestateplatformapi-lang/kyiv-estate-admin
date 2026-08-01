$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$envFile = Join-Path $root '.env'
if (Test-Path $envFile) {
  Get-Content $envFile | ForEach-Object {
    if ($_ -match '^\s*([^#=]+?)\s*=\s*(.*)\s*$') {
      [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim(), 'Process')
    }
  }
}
$venvPython = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPython)) {
  $py = Get-Command py -ErrorAction SilentlyContinue
  if (-not $py) { throw 'Python 3.11+ was not found. Install Python and run this launcher again.' }
  & $py.Source -3 -m venv (Join-Path $root '.venv')
  & $venvPython -m pip install --upgrade pip
  & $venvPython -m pip install -r (Join-Path $root 'requirements.txt')
}
if (-not $env:PORT) { $env:PORT = '8795' }
$url = "http://127.0.0.1:$($env:PORT)"
try { Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 2 | Out-Null } catch {
  Start-Process -FilePath $venvPython -ArgumentList 'app.py' -WorkingDirectory $root -WindowStyle Hidden
  for ($i = 0; $i -lt 30; $i++) { Start-Sleep -Milliseconds 500; try { Invoke-WebRequest "$url/api/health" -UseBasicParsing -TimeoutSec 1 | Out-Null; break } catch {} }
}
Start-Process $url
