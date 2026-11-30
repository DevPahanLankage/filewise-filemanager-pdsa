param([switch]$SkipTests, [string]$PythonExecutable)

$ErrorActionPreference = 'Stop'
$filewiseRoot = Split-Path -Parent $PSScriptRoot
$filewisePython = if ($PythonExecutable) { $PythonExecutable } else {
    Join-Path $filewiseRoot '.venv\Scripts\python.exe'
}
if (-not (Test-Path -LiteralPath $filewisePython)) {
    throw 'Create .venv and install requirements-lock.txt first.'
}
Push-Location $filewiseRoot
try {
    if (-not $SkipTests) {
        & $filewisePython -m pytest -q
        if ($LASTEXITCODE -ne 0) { throw 'Tests failed; build stopped.' }
    }
    & $filewisePython -m PyInstaller --noconfirm --onedir --windowed --noupx `
        --name FileWise --paths src --collect-data filewise --hidden-import win32timezone `
        --hidden-import win32com.server.util --hidden-import win32com.server.dispatcher `
        --distpath dist --workpath artifacts/pyinstaller-build --specpath artifacts `
        scripts/launch_filewise.py
    if ($LASTEXITCODE -ne 0) { throw 'Executable build failed.' }
    $filewiseExecutable = Join-Path $filewiseRoot 'dist\FileWise\FileWise.exe'
    $filewiseCheck = Start-Process -FilePath $filewiseExecutable -ArgumentList '--self-check' `
        -WindowStyle Hidden -Wait -PassThru
    if ($filewiseCheck.ExitCode -ne 0) { throw 'Packaged executable self-check failed.' }
    Copy-Item -LiteralPath README.md -Destination dist/FileWise/README.md
    Copy-Item -LiteralPath docs/USER_GUIDE.md -Destination dist/FileWise/USER_GUIDE.md
    # Newly scanned DLL/ZIP files can briefly be held by Windows security tools.
    for ($filewiseAttempt = 1; $filewiseAttempt -le 3; $filewiseAttempt++) {
        try {
            Compress-Archive -Path dist/FileWise -DestinationPath dist/FileWise-Windows.zip -Force
            break
        } catch {
            if ($filewiseAttempt -eq 3) { throw }
            Start-Sleep -Milliseconds 750
        }
    }
    Write-Output 'Verified executable: dist\FileWise\FileWise.exe'
    Write-Output 'Distribution archive: dist\FileWise-Windows.zip'
} finally {
    Pop-Location
}
