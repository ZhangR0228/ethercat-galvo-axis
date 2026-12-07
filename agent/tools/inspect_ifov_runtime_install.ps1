$ErrorActionPreference='Stop'
$taskRoot='E:\IFOV\agent\build\ifov_runtime_20261118'
New-Item -ItemType Directory -Path $taskRoot -Force | Out-Null
$product='{64171E64-0F7C-4976-A6FF-8357251A6911}'
$package='C:\Users\ZHANGR~1\AppData\Local\Temp\{E82D21E9-58F2-4E31-9351-248F5191A04A}\Beckhoff TwinCAT 3.1.msi'
$installer=New-Object -ComObject WindowsInstaller.Installer
$database=$installer.OpenDatabase($package,0)
$features=New-Object 'System.Collections.Generic.List[object]'
$view=$database.OpenView('SELECT `Feature`, `Title`, `Level` FROM `Feature`')
$view.Execute()
while($record=$view.Fetch()) {
    $feature=$record.StringData(1)
    $state=$installer.FeatureState($product,$feature)
    $features.Add([PSCustomObject]@{Feature=$feature;Title=$record.StringData(2);Level=$record.IntegerData(3);InstalledState=$state})
}
$view.Close()
$serviceRows=New-Object 'System.Collections.Generic.List[object]'
try {
    $view=$database.OpenView('SELECT `Name`, `DisplayName`, `Component_`, `StartType`, `ServiceType` FROM `ServiceInstall`')
    $view.Execute()
    while($record=$view.Fetch()) {
        $serviceRows.Add([PSCustomObject]@{Name=$record.StringData(1);DisplayName=$record.StringData(2);Component=$record.StringData(3);StartType=$record.IntegerData(4);ServiceType=$record.IntegerData(5)})
    }
    $view.Close()
} catch { $serviceRows.Add([PSCustomObject]@{ReadError=$_.Exception.Message}) }
$report=[PSCustomObject]@{ReadOnly=$true;ProductCode=$product;Package=$package;Features=@($features.ToArray());ServiceInstall=@($serviceRows.ToArray())}
$report | ConvertTo-Json -Depth 5 | Set-Content -LiteralPath (Join-Path $taskRoot 'msi_features.json') -Encoding UTF8
$report | ConvertTo-Json -Depth 5
