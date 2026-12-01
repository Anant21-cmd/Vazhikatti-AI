$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Vazhikatti Local Launcher ===" -ForegroundColor Cyan

# 1. Start Ollama if not already running on port 11434
$ollamaRunning = $false
try {
    Invoke-RestMethod -Uri "http://localhost:11434/api/tags" -TimeoutSec 2 | Out-Null
    $ollamaRunning = $true
    Write-Host "[OK] Ollama is already running." -ForegroundColor Green
} catch {
    $ollamaCmd = Get-Command ollama -ErrorAction SilentlyContinue
    $ollamaExe = if ($ollamaCmd) { $ollamaCmd.Source } else { Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe" }

    if (Test-Path $ollamaExe) {
        Write-Host "[..] Starting Ollama server..." -ForegroundColor Yellow
        Start-Process -FilePath $ollamaExe -ArgumentList "serve" -WindowStyle Hidden
        Start-Sleep -Seconds 3
        $ollamaRunning = $true
        Write-Host "[OK] Ollama started." -ForegroundColor Green
    } else {
        Write-Host "[!] Ollama not found. App will run in Offline Smart Guide mode." -ForegroundColor Yellow
    }
}

# 2. Ensure virtual environment exists
$venvPython = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$venvStreamlit = Join-Path $PSScriptRoot ".venv\Scripts\streamlit.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "[..] Creating Python virtual environment and installing dependencies..." -ForegroundColor Yellow
    python -m venv (Join-Path $PSScriptRoot ".venv")
    & $venvPython -m pip install -r (Join-Path $PSScriptRoot "requirements.txt")
}

# 3. Launch Streamlit app
Write-Host "[..] Starting Vazhikatti at http://localhost:8501 ..." -ForegroundColor Cyan
& $venvStreamlit run (Join-Path $PSScriptRoot "app.py")
