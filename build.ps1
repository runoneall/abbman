$ErrorActionPreference = 'Stop'

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Create .venv and install requirements.txt before building.'
}

$previousCacheDir = $env:NUITKA_CACHE_DIR
$env:NUITKA_CACHE_DIR = Join-Path $PSScriptRoot '.nuitka-cache'

Push-Location $PSScriptRoot
try {
    & $python -m nuitka `
        --mingw64 `
        --enable-plugin=tk-inter `
        --standalone `
        --onefile `
        --windows-console-mode=disable `
        --assume-yes-for-downloads `
        --output-dir=build `
        main.py
    $buildExitCode = $LASTEXITCODE
}

finally {
    Pop-Location
    $env:NUITKA_CACHE_DIR = $previousCacheDir
}

exit $buildExitCode
