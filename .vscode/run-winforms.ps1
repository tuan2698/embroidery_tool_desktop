param([switch]$PrepareDebug)

$ErrorActionPreference = 'Stop'
$workspace = Split-Path -Parent $PSScriptRoot
$archivePath = Join-Path $workspace 'dist\Mau-Theu-WinForms-x64.zip'
if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf)) {
    throw "WinForms package not found: $archivePath"
}

$archive = Get-Item -LiteralPath $archivePath
$package = Join-Path $workspace 'dist\WinForms-vscode'
$executable = Join-Path $package 'MauTheu.exe'
$packagedRunner = Join-Path $package 'runner'
$stampPath = Join-Path $package '.archive-stamp'
$archiveStamp = "$($archive.Length)-$($archive.LastWriteTimeUtc.Ticks)"

if (-not (Test-Path -LiteralPath $stampPath -PathType Leaf) -or
    (Get-Content -LiteralPath $stampPath -TotalCount 1) -ne $archiveStamp -or
    -not (Test-Path -LiteralPath $executable -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $packagedRunner 'runtime\python.exe') -PathType Leaf) -or
    -not (Test-Path -LiteralPath (Join-Path $packagedRunner 'models\loai-mui.json.gz') -PathType Leaf)) {
    Expand-Archive -LiteralPath $archivePath -DestinationPath $package -Force
    Set-Content -LiteralPath $stampPath -Value $archiveStamp
}

if (-not $PrepareDebug) {
    Start-Process -FilePath $executable -WorkingDirectory $package
    return
}

$projectDirectory = Join-Path $workspace 'winforms\src\MauTheu.WinForms'
$project = Join-Path $projectDirectory 'MauTheu.WinForms.csproj'
dotnet build $project -c Debug
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$debugOutput = Join-Path $projectDirectory 'bin\Debug\net10.0-windows'
$debugRunner = Join-Path $debugOutput 'runner'
Copy-Item -LiteralPath $packagedRunner -Destination $debugOutput -Recurse -Force
Copy-Item -LiteralPath (Join-Path $workspace 'HUONG_DAN_WINDOWS.md') -Destination $debugOutput -Force

$runnerSources = @('ve_theu.py', 'approved_drawing.py', 'mau_theu.py', 'native_shapes.py', 'stitch_engine.py', 'windows_apps.py', 'pes_export.py', 'artwork_import.py', 'embroidery_codec.py')
foreach ($source in $runnerSources) {
    Copy-Item -LiteralPath (Join-Path $workspace $source) -Destination $debugRunner -Force
}
Copy-Item -LiteralPath (Join-Path $workspace 'embroidery_formats') -Destination $debugRunner -Recurse -Force
$model = Join-Path $workspace 'models\loai-mui.json.gz'
Copy-Item -LiteralPath $model -Destination (Join-Path $debugRunner 'models') -Force
