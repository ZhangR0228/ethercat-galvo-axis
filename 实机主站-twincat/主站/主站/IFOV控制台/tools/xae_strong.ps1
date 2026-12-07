param([ValidateSet('Status','Build','ReadBuild','IsolatedBuild','Show','NewWindow')][string]$Action='Status',[string]$Instance='',[string]$SolutionPath='',[switch]$PrepareNc)
$ErrorActionPreference='Stop'
if($Action -in @('Status','Build','ReadBuild','Show') -and [string]::IsNullOrWhiteSpace($Instance)) {
    throw "Specify -Instance with the observed XAE ROT moniker. Use NewWindow to open this solution in a new visible instance, or IsolatedBuild for a separate compiler instance."
}
. (Join-Path $PSScriptRoot 'xae_message_filter.ps1')
$public='C:\Program Files (x86)\Beckhoff\TcXaeShell\Common7\IDE\PublicAssemblies'
$refs=@((Join-Path $public 'envdte.dll'),(Join-Path $public 'envdte80.dll'),'C:\TwinCAT\Functions\TwinCAT AMLDataExchange\TCatSysManagerLib.dll','System.dll','System.Core.dll','System.Windows.Forms.dll')
foreach($path in $refs) { if($path -match '^[A-Za-z]:') { [Reflection.Assembly]::LoadFrom($path) | Out-Null } }
Add-Type -Path (Join-Path $PSScriptRoot 'XaeBridge.cs') -ReferencedAssemblies $refs
$base=Split-Path -Parent $PSScriptRoot
if($SolutionPath -eq '') { $SolutionPath=Join-Path $base (([string][char]0x5DE5)+([string][char]0x7A0B)+'\IFOV_Console.sln') }
if($Action -eq 'Status') { [IfovXaeBridge]::Status($Instance) | ConvertTo-Json -Depth 7 }
elseif($Action -eq 'Show') { [IfovXaeBridge]::ShowAndBuild($Instance,$SolutionPath,(Join-Path $base 'native_validation')) | ConvertTo-Json -Depth 7 }
elseif($Action -eq 'NewWindow') { [IfovXaeBridge]::NewWindowAndBuild($SolutionPath) | ConvertTo-Json -Depth 7 }
else {
    if($Action -eq 'IsolatedBuild') {
        try { $result=[IfovXaeBridge]::IsolatedBuild($SolutionPath,(Join-Path $base 'native_validation'),[bool]$PrepareNc) }
        catch { Write-Output $_.Exception.ToString(); throw }
    } elseif($Action -eq 'ReadBuild') { $result=[IfovXaeBridge]::ReadBuild($Instance,$SolutionPath,(Join-Path $base 'native_validation')) }
    else { $result=[IfovXaeBridge]::Build($Instance,$SolutionPath,(Join-Path $base 'native_validation')) }
    $result | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath (Join-Path $base 'native_validation\build_result.json') -Encoding UTF8
    $result | ConvertTo-Json -Depth 7
}
