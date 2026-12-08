# Assembles a Hugging Face Docker Space folder from backend/ (API dependencies only).
# Usage (from the repo root):   .\deploy\make_hf_space.ps1
# Then:  cd deploy\hf-space ; git init ; git remote add space https://huggingface.co/spaces/<user>/<space> ; git add . ; git commit -m deploy ; git push space main
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $PSScriptRoot "hf-space"
if (Test-Path $out) { Remove-Item $out -Recurse -Force }
New-Item -ItemType Directory $out | Out-Null
Copy-Item "$root\backend\Dockerfile.api" "$out\Dockerfile"
Copy-Item "$root\backend\requirements-api.txt" "$out\requirements-api.txt"
robocopy "$root\backend\app" "$out\app" /E /XD __pycache__ /XF *.pyc | Out-Null
@"
---
title: SatSitRep API
emoji: 🛰️
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---
SatSitRep API: flood and landslide situation reports from Sentinel radar. Secrets are set in the Space settings, never in this repo.
"@ | Set-Content "$out\README.md" -Encoding UTF8
# the deployed image must not carry heavy geo libraries or secrets
$bad = Select-String -Path "$out\requirements-api.txt" -Pattern "rasterio|geopandas|torch|numpy|scipy" -ErrorAction SilentlyContinue
if ($bad) { throw "requirements-api.txt contains a pipeline-only package" }
if (Test-Path "$out\.env") { throw ".env must not be in the Space" }
Write-Host "Space folder ready: $out"
