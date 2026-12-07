param([string]$VSInstance = '')
$ErrorActionPreference = 'Stop'
$workspaceRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..\..\..\..'))
$buildDir = Join-Path $workspaceRoot 'agent\build\commissioning-tests'
if (-not $VSInstance) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (Test-Path -LiteralPath $vswhere) {
        $VSInstance = & $vswhere -latest -products '*' -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    }
}
$configure = @('-S', $PSScriptRoot, '-B', $buildDir, '-G', 'Visual Studio 17 2022', '-A', 'x64')
if ($VSInstance) { $configure += "-DCMAKE_GENERATOR_INSTANCE=$VSInstance" }
& cmake @configure
if ($LASTEXITCODE -ne 0) { throw 'CMake configure failed' }
& cmake --build $buildDir --config Release --parallel
if ($LASTEXITCODE -ne 0) { throw 'Build failed' }
& ctest --test-dir $buildDir -C Release --output-on-failure
if ($LASTEXITCODE -ne 0) { throw 'Offline tests failed' }
Write-Host "Built and tested: $buildDir\Release"
Write-Host 'No hardware test was started.'
