function New-Stm32BuildWorkspace {
    param(
        [Parameter(Mandatory)][string]$ProjectRoot,
        [Parameter(Mandatory)][string]$WorkspaceRoot,
        [Parameter(Mandatory)][string]$Name,
        [switch]$NestedSolution
    )

    # CMSIS-Toolbox on Windows can fail to open projects under Chinese paths.
    $buildRoot = Join-Path $WorkspaceRoot "agent\build\$Name-$([Guid]::NewGuid().ToString('N'))"
    $mdkRoot = Join-Path $buildRoot 'MDK-ARM'
    New-Item -ItemType Directory -Path $mdkRoot -Force | Out-Null
    foreach ($folder in 'Core', 'BSP', 'ESC', 'SSC', 'Drivers') {
        Copy-Item -LiteralPath (Join-Path $ProjectRoot $folder) -Destination $buildRoot -Recurse
    }
    $sourceMdk = Join-Path $ProjectRoot 'MDK-ARM'
    foreach ($item in 'RTE', 'test1.cproject.yml', 'startup_stm32f407xx.s', 'test1_HL_IO_test1512.sct') {
        Copy-Item -LiteralPath (Join-Path $sourceMdk $item) -Destination $mdkRoot -Recurse
    }
    $sourceSolution = $sourceMdk
    $solutionRoot = $mdkRoot
    if ($NestedSolution) {
        $sourceSolution = Join-Path $sourceMdk 'cmsis-fsmc'
        $solutionRoot = Join-Path $mdkRoot 'cmsis-fsmc'
        New-Item -ItemType Directory -Path $solutionRoot | Out-Null
    }
    foreach ($item in '.cmsis', 'test1.csolution.yml', 'test1.cbuild-pack.yml', 'vcpkg-configuration.json') {
        Copy-Item -LiteralPath (Join-Path $sourceSolution $item) -Destination $solutionRoot -Recurse
    }
    return $solutionRoot
}
