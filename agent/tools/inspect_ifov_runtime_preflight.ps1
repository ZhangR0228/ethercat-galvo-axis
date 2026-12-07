$ErrorActionPreference='Stop'
$taskRoot='E:\IFOV\agent\build\ifov_runtime_20261118'
New-Item -ItemType Directory -Path $taskRoot -Force | Out-Null
$serviceNames=@('TcSysSrv','TcRouter','TcRTime','TcIo','TcRtObjects','TcRtsObjects','TcRtEther','TcEther','TcAmsSrv')
$services=foreach($name in $serviceNames) {
    $service=Get-Service -Name $name -ErrorAction SilentlyContinue
    $reg=Get-ItemProperty -LiteralPath ('HKLM:\SYSTEM\CurrentControlSet\Services\'+$name) -ErrorAction SilentlyContinue
    [PSCustomObject]@{Name=$name;ScmPresent=($null -ne $service);Status=if($service){[string]$service.Status}else{$null};RegistryPresent=($null -ne $reg);ImagePath=$reg.ImagePath;Start=$reg.Start;Type=$reg.Type;Depends=$reg.DependOnService}
}
$guardError=$null
try { $guard=Get-CimInstance -Namespace 'root\Microsoft\Windows\DeviceGuard' -ClassName Win32_DeviceGuard | Select-Object VirtualizationBasedSecurityStatus,SecurityServicesConfigured,SecurityServicesRunning }
catch { $guard=$null;$guardError=$_.Exception.Message }
$computer=Get-CimInstance Win32_ComputerSystem | Select-Object Manufacturer,Model,HypervisorPresent
$operatingSystem=Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,LastBootUpTime
$network=Get-NetAdapter | Where-Object { $_.HardwareInterface -eq $true } | Select-Object Name,InterfaceDescription,InterfaceGuid,ifIndex,MacAddress,Status,LinkSpeed
$bindings=Get-NetAdapterBinding -AllBindings | Where-Object { $_.ComponentID -match '^TC|Beckhoff|TwinCAT' -or $_.DisplayName -match 'TwinCAT|Beckhoff' } | Select-Object Name,ComponentID,DisplayName,Enabled
$bootText=(& bcdedit.exe /enum '{current}' 2>&1 | Out-String)
$bootText | Set-Content -LiteralPath (Join-Path $taskRoot 'boot_readonly.txt') -Encoding UTF8
$signatures=foreach($path in @('C:\TwinCAT\3.1\System\TCATSysSrv.exe','C:\TwinCAT\3.1\Driver\TcRouter.sys','C:\TwinCAT\3.1\Driver\TcRTime.sys','E:\Downloads\TC31-Full-Setup.3.1.4024.79.exe')) {
    if(Test-Path -LiteralPath $path) {
        $signature=Get-AuthenticodeSignature -LiteralPath $path
        [PSCustomObject]@{Path=$path;Status=[string]$signature.Status;Signer=$signature.SignerCertificate.Subject;ProductVersion=(Get-Item -LiteralPath $path).VersionInfo.ProductVersion}
    }
}
$session=Get-ItemProperty -LiteralPath 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager'
$report=[PSCustomObject]@{
    ReadOnly=$true;TimestampUtc=[DateTime]::UtcNow.ToString('o');Computer=$computer;OperatingSystem=$operatingSystem
    DeviceGuard=$guard;DeviceGuardReadError=$guardError;Services=@($services);PhysicalNetwork=@($network);TwinCatNetworkBindings=@($bindings)
    CbsRebootPending=(Test-Path -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending')
    MsiInProgress=(Test-Path -LiteralPath 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Installer\InProgress')
    PendingTwinCatRenames=@($session.PendingFileRenameOperations | Where-Object { $_ -match 'TwinCAT|TcRTime|TcIo|TcRouter' })
    Signatures=@($signatures);SystemMutations=@();HardwareOutputsRequested=$false
}
$report | ConvertTo-Json -Depth 7 | Set-Content -LiteralPath (Join-Path $taskRoot 'preflight.json') -Encoding UTF8
[PSCustomObject]@{HypervisorPresent=$computer.HypervisorPresent;DeviceGuard=$guard;Services=@($services);TwinCatNetworkBindings=@($bindings);CbsRebootPending=$report.CbsRebootPending;MsiInProgress=$report.MsiInProgress;Signatures=@($signatures)} | ConvertTo-Json -Depth 6
