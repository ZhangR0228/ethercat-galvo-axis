$ErrorActionPreference = 'Stop'
$recordRoot = 'E:\IFOV\agent\twincat_cleanup_20261114'
$comKey = 'SOFTWARE\Classes\CLSID\{3d09c1ca-2bcc-40b7-b9bb-3f3ec143a87b}\InprocServer32'
$realDll = 'D:\VMware\vmnetbridge.dll'
$signature = Get-AuthenticodeSignature -LiteralPath $realDll
$company = (Get-Item -LiteralPath $realDll).VersionInfo.CompanyName
$hash = (Get-FileHash -LiteralPath $realDll -Algorithm SHA256).Hash
if ($signature.Status -ne 'Valid' -or $company -ne 'VMware, Inc.' -or
    $signature.SignerCertificate.Subject -notmatch '^CN=Microsoft Windows Hardware Compatibility Publisher,' -or
    $hash -ne '59F8B54C435A34A2D6013B5DD2C019DC31E73DD15C8E2E49B0A2CAA7391E8C6C') {
    throw 'Existing VMware DLL does not match the verified signed binary.'
}
$key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey($comKey, $true)
if (-not $key) { throw 'Expected VMware COM registration is missing.' }
$oldValue = $key.GetValue('', $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
$oldKind = $key.GetValueKind('')
if ($oldValue -ne 'D:\vmnetbridge.dll' -or (Test-Path -LiteralPath $oldValue)) {
    $key.Dispose()
    throw 'Expected missing VMware path has changed; inspect before proceeding.'
}
& reg.exe export ('HKLM\'+$comKey) (Join-Path $recordRoot 'vmware_notify_original.reg') /y | Out-Null
$outcomes = New-Object 'System.Collections.Generic.List[object]'
try {
    $key.SetValue('', $realDll, $oldKind)
    foreach ($id in @('tcrtefilter', 'beckhoff_tcether', 'nonpnpnetworkinterface\{111cfb21-adf0-4b65-bedb-645d90ac1ba9}')) {
        $output = @(& 'C:\Windows\System32\netcfg.exe' -v -u $id 2>&1)
        $code = $LASTEXITCODE
        $output | Set-Content -LiteralPath (Join-Path $recordRoot (($id -replace '[^A-Za-z0-9_-]','_')+'_netcfg_final.log')) -Encoding UTF8
        $outcomes.Add([PSCustomObject]@{Component=$id;ExitCode=$code;Output=($output -join "`n")})
        Write-Output ($id+' exit='+$code)
        Write-Output ($output -join "`n")
    }
} finally {
    $key.SetValue('', $oldValue, $oldKind)
    $restored = $key.GetValue('', $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) -eq $oldValue
    $key.Dispose()
    Write-Output ('Original VMware COM registration restored='+$restored)
    ConvertTo-Json -InputObject @($outcomes.ToArray()) -Depth 4 |
        Set-Content -LiteralPath (Join-Path $recordRoot 'network_uninstall_final.json') -Encoding UTF8
}
& 'C:\Windows\System32\netcfg.exe' -s n |
    Set-Content -LiteralPath (Join-Path $recordRoot 'network_components_final.txt') -Encoding UTF8
Get-Content -LiteralPath (Join-Path $recordRoot 'network_components_final.txt') |
    Select-String -Pattern 'TwinCAT|Beckhoff|TcRte|TcEther'
Get-NetAdapter -Name 'WLAN' | Select-Object Name, Status, LinkSpeed | ConvertTo-Json
