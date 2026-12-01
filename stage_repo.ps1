$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
Write-Host "[*] Running codec self-test..."
python ao3_codec.py
if ($LASTEXITCODE -ne 0) { Write-Error "Codec test failed"; exit 1 }
Write-Host "[*] Running unit tests and benchmark reproducibility check..."
python -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { Write-Error "Unit tests failed"; exit 1 }
python bench/run_benchmarks.py --check
if ($LASTEXITCODE -ne 0) { Write-Error "Benchmarks drifted; run python bench/run_benchmarks.py and review"; exit 1 }
Write-Host "[*] Regenerating SHA256MANIFEST.txt over every tracked file (stage new files with git add first)..."
python tools/ao3_manifest.py generate
if ($LASTEXITCODE -ne 0) { Write-Error "Manifest generation failed"; exit 1 }
Write-Host "[+] Next: python tools/ao3_manifest.py sign --key <release private key>"
Write-Host "[+] Then: python tools/ao3_manifest.py verify --strict; python tools/ao3_manifest.py verify-sig"
