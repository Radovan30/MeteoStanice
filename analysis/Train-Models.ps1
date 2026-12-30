# Run the thesis experiment with the 30 December export. Use train_models.py for other periods.
[CmdletBinding()]
param(
    [Parameter(Mandatory, Position=0)]
    [ValidateSet('tree', 'iforest', 'both')]
    [string]$Model,
    [Parameter(Mandatory, Position=1)]
    [string]$DataDir,
    [string]$OutDir = (Join-Path $PSScriptRoot 'vysledky_modely'),
    [string]$Python = 'python',
    [ValidateRange(1,600)][int]$TrainCopies = 40,
    [ValidateRange(1,10000)][int]$TestCopies = 20
)
$ErrorActionPreference = 'Stop'
$previousPath = $env:PYTHONPATH
$previousUtf8 = $env:PYTHONUTF8
try {
    $env:PYTHONUTF8 = '1'
    if ($Python -eq 'python' -and (Test-Path "$PSScriptRoot/.venv/deps")) {
        $env:PYTHONPATH = (@("$PSScriptRoot/.venv/onnx", "$PSScriptRoot/.venv/deps", $previousPath) |
            Where-Object { $_ }) -join [IO.Path]::PathSeparator
    }
    $options = @(
        '--samples', (Join-Path $DataDir 'SensorsSample_30.12.2026.csv'),
        '--stations', (Join-Path $DataDir 'Stations_20.12.2026.csv'),
        '--from', '2026-12-21T23:00Z', '--train-to', '2026-12-28T04:10Z',
        '--test-from', '2026-12-28T07:40Z', '--to', '2026-12-30T02:00Z',
        '--train-copies', $TrainCopies, '--test-copies', $TestCopies, '--out', $OutDir
    )
    & $Python (Join-Path $PSScriptRoot 'train_models.py') $Model.ToLowerInvariant() @options
    if ($LASTEXITCODE -ne 0) { throw "Training failed (exit $LASTEXITCODE)." }
}
finally {
    $env:PYTHONPATH = $previousPath
    $env:PYTHONUTF8 = $previousUtf8
}
