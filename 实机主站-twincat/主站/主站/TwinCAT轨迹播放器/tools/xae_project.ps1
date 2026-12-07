[CmdletBinding()]
param(
    [ValidateSet('Bootstrap','Inspect','Build','Sync')][string]$Action = 'Inspect',
    [string]$PackageRoot = '',
    [string]$Instance = '!TcXaeShell.DTE.15.0:15540'
)
$ErrorActionPreference = 'Stop'
if ($PackageRoot -eq '') { $PackageRoot = Split-Path -Parent $PSScriptRoot }
. (Join-Path $PSScriptRoot 'xae_message_filter.ps1')
Add-Type -AssemblyName System.Windows.Forms
$PackageRoot = [IO.Path]::GetFullPath($PackageRoot)
$projectRoot = Join-Path $PackageRoot 'project'
$evidence = Join-Path $PackageRoot 'native_validation'
New-Item -ItemType Directory -Path $evidence -Force | Out-Null
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class IfovXaeRot {
    [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int reserved,out IRunningObjectTable rot);
    [DllImport("ole32.dll")] static extern int CreateBindCtx(int reserved,out IBindCtx ctx);
    public static object Find(string wanted) {
        IRunningObjectTable rot; Marshal.ThrowExceptionForHR(GetRunningObjectTable(0,out rot));
        IEnumMoniker e; rot.EnumRunning(out e); var m=new IMoniker[1];
        try { while(e.Next(1,m,IntPtr.Zero)==0) {
            IBindCtx ctx; CreateBindCtx(0,out ctx);
            try { string n; m[0].GetDisplayName(ctx,null,out n);
                if(n==wanted) { object o; rot.GetObject(m[0],out o); return o; }
            } finally { Marshal.ReleaseComObject(ctx); Marshal.ReleaseComObject(m[0]); }
        }} finally { Marshal.ReleaseComObject(e); Marshal.ReleaseComObject(rot); }
        throw new InvalidOperationException("Observed TwinCAT instance is not running: "+wanted);
    }
}
'@
$dte = [IfovXaeRot]::Find($Instance)
$solutionFile = Join-Path $projectRoot 'IFOV_Controller.sln'
if ($Action -eq 'Bootstrap') {
    if ($dte.Solution.FullName -ne '' -or $dte.Solution.Projects.Count -gt 0) { throw 'Bootstrap requires an empty, saved XAE window.' }
    if (Test-Path -LiteralPath $solutionFile) { throw 'The target solution already exists; inspect it instead of replacing it.' }
    New-Item -ItemType Directory -Path $projectRoot -Force | Out-Null
    $dte.Solution.Create($projectRoot, 'IFOV_Controller')
    $template='C:\TwinCAT\3.1\Components\Base\PrjTemplate\TwinCAT Project.tsproj'
    $configurationFolder=Join-Path $projectRoot 'IFOV_Controller'
    $tcProject=$dte.Solution.AddFromTemplate($template,$configurationFolder,'IFOV_Controller',$false)
    if (-not $tcProject) { $tcProject=$dte.Solution.Projects.Item(1) }
    $sys=$tcProject.Object
    Write-Output 'Created offline TwinCAT system project.'
    $plcRoot=$sys.LookupTreeItem('TIPC')
    $plcRoot.CreateChild('IFOV_PLC',0,'','Standard PLC Template') | Out-Null
    $nested='TIPC^IFOV_PLC^IFOV_PLC Project'
    foreach ($kind in @('DUT','GVL','POU')) {
        $folder=@{DUT='DUTs';GVL='GVLs';POU='POUs'}[$kind]
        $target=$sys.LookupTreeItem($nested+'^'+$folder)
        foreach($file in Get-ChildItem -LiteralPath (Join-Path $PackageRoot ('import\'+$kind)) -File) {
            $target.CreateChild([string]$file.BaseName,58,'',[string]$file.FullName) | Out-Null
            Write-Output ('Imported '+$file.BaseName)
        }
    }
    $references=$sys.LookupTreeItem($nested+'^References')
    $references.AddLibrary('Tc2_EtherCAT','3.8.2.0','Beckhoff Automation GmbH')
    $references.AddLibrary('Tc2_MC2','3.3.75.0','Beckhoff Automation GmbH')
    $main=$sys.LookupTreeItem($nested+'^POUs^MAIN')
    $main.ImplementationText="// Single entry point; never add MAIN_IFOV to a second task.`r`nMAIN_IFOV();"
    $sys.ConfigurationManager.ActiveTargetPlatform='TwinCAT RT (x64)'
    $dte.ExecuteCommand('File.SaveAll')
    $dte.Solution.SaveAs($solutionFile)
} else {
    if ($dte.Solution.FullName -ne $solutionFile) { throw ('Active solution does not match the generated project: '+$dte.Solution.FullName) }
    $tcProject=$dte.Solution.Projects.Item(1)
    $sys=$tcProject.Object
}
$nested='TIPC^IFOV_PLC^IFOV_PLC Project'
if ($Action -eq 'Sync') {
    foreach($kind in @('DUT','GVL','POU')) {
        $folder=@{DUT='DUTs';GVL='GVLs';POU='POUs'}[$kind]
        foreach($file in Get-ChildItem -LiteralPath (Join-Path $PackageRoot ('import\'+$kind)) -File) {
            [xml]$xml=Get-Content -LiteralPath $file.FullName -Raw -Encoding UTF8
            $node=$sys.LookupTreeItem($nested+'^'+$folder+'^'+$file.BaseName)
            $object=$xml.TcPlcObject.$kind
            $node.DeclarationText=[string]$object.Declaration.'#cdata-section'
            if($kind -eq 'POU') { $node.ImplementationText=[string]$object.Implementation.ST.'#cdata-section' }
        }
    }
    $dte.ExecuteCommand('File.SaveAll')
}
$task=$sys.LookupTreeItem($nested+'^PlcTask')
$task.ProduceXml($false) | Set-Content -LiteralPath (Join-Path $evidence 'plc_task.xml') -Encoding UTF8
$sys.LookupTreeItem('TIRT').ProduceXml($false) | Set-Content -LiteralPath (Join-Path $evidence 'realtime.xml') -Encoding UTF8
$sys.LookupTreeItem('TIPC').ProduceXml($false) | Set-Content -LiteralPath (Join-Path $evidence 'plc_tree.xml') -Encoding UTF8
if ($Action -eq 'Build') {
    $sys.ConfigurationManager.ActiveTargetPlatform='TwinCAT RT (x64)'
    $dte.ExecuteCommand('File.SaveAll')
    Write-Output 'Starting native XAE Build (no runtime activation).'
    $dte.Solution.SolutionBuild.Build($false)
    $deadline=(Get-Date).AddMinutes(2)
    do {
        [Windows.Forms.Application]::DoEvents()
        Start-Sleep -Milliseconds 100
        $state=$dte.Solution.SolutionBuild.BuildState
        if((Get-Date) -gt $deadline) { throw 'Build status did not complete within two minutes.' }
    } while($state -eq 2)
    Write-Output ('Native build completed: LastBuildInfo='+$dte.Solution.SolutionBuild.LastBuildInfo)
    [PSCustomObject]@{Time=(Get-Date).ToString('o');LastBuildInfo=$dte.Solution.SolutionBuild.LastBuildInfo;BuildState=$state;HardwareActivated=$false} |
        ConvertTo-Json | Set-Content -LiteralPath (Join-Path $evidence 'build_status.json') -Encoding UTF8
    $errors=New-Object 'System.Collections.Generic.List[object]'
    $list=$dte.ToolWindows.ErrorList.ErrorItems
    for($i=1;$i -le $list.Count;$i++) {
        $item=$list.Item($i)
        $errors.Add([PSCustomObject]@{Severity=$item.ErrorLevel;Description=$item.Description;File=$item.FileName;Line=$item.Line;Project=$item.Project})
    }
    $result=[PSCustomObject]@{Time=(Get-Date).ToString('o');Solution=$dte.Solution.FullName;Platform=$sys.ConfigurationManager.ActiveTargetPlatform;LastBuildInfo=$dte.Solution.SolutionBuild.LastBuildInfo;Messages=@($errors.ToArray());HardwareActivated=$false}
    $result | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath (Join-Path $evidence 'build_result.json') -Encoding UTF8
    $result | ConvertTo-Json -Depth 6
} else {
    [PSCustomObject]@{Action=$Action;Solution=$dte.Solution.FullName;Platform=$sys.ConfigurationManager.ActiveTargetPlatform;ProjectFile=$tcProject.FullName;HardwareActivated=$false} | ConvertTo-Json
}
