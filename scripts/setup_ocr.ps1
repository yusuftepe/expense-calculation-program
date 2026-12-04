# Installs Tesseract OCR (if missing) and downloads the English + Turkish language data
# into the project's ./tessdata folder. Run from the project root:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_ocr.ps1
$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
$tesseract = "C:\Program Files\Tesseract-OCR\tesseract.exe"

if (-not (Test-Path $tesseract)) {
    Write-Host "Installing Tesseract OCR with winget..."
    winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
} else {
    Write-Host "Tesseract already installed: $tesseract"
}

$tessdata = Join-Path $projectRoot "tessdata"
New-Item -ItemType Directory -Force $tessdata | Out-Null
foreach ($lang in @("eng", "tur", "osd")) {
    $target = Join-Path $tessdata "$lang.traineddata"
    if (-not (Test-Path $target)) {
        Write-Host "Downloading $lang.traineddata ..."
        Invoke-WebRequest -Uri "https://github.com/tesseract-ocr/tessdata/raw/main/$lang.traineddata" -OutFile $target
    }
}
& $tesseract --version | Select-Object -First 1
Write-Host "Languages available in $tessdata :"
& $tesseract --tessdata-dir "$tessdata" --list-langs
