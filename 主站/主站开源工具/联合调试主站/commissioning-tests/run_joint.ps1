param(
    [switch]$Run,
    [string]$IfName = '',
    [int]$AxisSlave = 0,
    [string]$AxisVendor = '',
    [string]$AxisProduct = '',
    [Parameter(Mandatory=$true)][double]$AxisCountsPerMm,
    [Parameter(Mandatory=$true)][double]$GalvoCodesPerMm,
    [Parameter(Mandatory=$true)][double]$AxisAmplitudeMm,
    [Parameter(Mandatory=$true)][double]$AxisLimitMm,
    [Parameter(Mandatory=$true)][double]$MaxSpeedMmS,
    [Parameter(Mandatory=$true)][double]$FollowingErrorMm,
    [Parameter(Mandatory=$true)][int]$GalvoLimitCode,
    [ValidateSet('split','hold-world')][string]$Coupling = 'hold-world',
    [double]$GalvoAmplitudeMm = 0,
    [double]$PeriodS = 4,
    [int]$Cycles = 2,
    [int]$CycleUs = 1000
)
$ErrorActionPreference = 'Stop'
$workspaceRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..\..'))
$exe = Join-Path $workspaceRoot 'agent\build\commissioning-tests\Release\galvo_axis_test.exe'
if (-not (Test-Path -LiteralPath $exe)) { throw 'Build first: .\build.ps1' }
function InvariantNumber([double]$Value) {
    return $Value.ToString('R', [Globalization.CultureInfo]::InvariantCulture)
}
$testArgs = @('--dry-run')
if ($Run) {
    if (-not $IfName -or $AxisSlave -lt 1 -or -not $AxisVendor -or -not $AxisProduct) {
        throw 'Run requires IfName, AxisSlave, AxisVendor and AxisProduct from the scan.'
    }
    $testArgs = @('--run','--ifname',$IfName,'--axis-slave',"$AxisSlave",'--axis-vendor',$AxisVendor,'--axis-product',$AxisProduct)
}
if ($Coupling -eq 'split' -and -not $PSBoundParameters.ContainsKey('GalvoAmplitudeMm')) {
    throw 'Split mode requires an explicit GalvoAmplitudeMm.'
}
$testArgs += @('--coupling',$Coupling,
    '--axis-counts-per-mm',(InvariantNumber $AxisCountsPerMm),
    '--galvo-codes-per-mm',(InvariantNumber $GalvoCodesPerMm),
    '--axis-amplitude-mm',(InvariantNumber $AxisAmplitudeMm),
    '--galvo-amplitude-mm',(InvariantNumber $GalvoAmplitudeMm),
    '--axis-limit-mm',(InvariantNumber $AxisLimitMm),
    '--max-speed-mm-s',(InvariantNumber $MaxSpeedMmS),
    '--max-following-error-mm',(InvariantNumber $FollowingErrorMm),
    '--galvo-limit-code',"$GalvoLimitCode",'--period-s',(InvariantNumber $PeriodS),
    '--cycles',"$Cycles",'--cycle-us',"$CycleUs")
Write-Host "Mode: $($testArgs[0]); coupling: $Coupling"
& $exe @testArgs
if ($LASTEXITCODE -ne 0) { throw "Test failed (exit $LASTEXITCODE). See the error and CSV path above." }
