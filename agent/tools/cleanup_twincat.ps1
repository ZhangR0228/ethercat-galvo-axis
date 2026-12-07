[CmdletBinding()]
param(
    [ValidateSet('Audit','Backup','Uninstall','Cleanup','Verify')]
    [string]$Mode = 'Audit',
    [string]$RecordRoot = 'E:\IFOV\agent\twincat_cleanup_20261114',
    [switch]$RestoreRemovalRoot
)

$ErrorActionPreference = 'Stop'
$recordFull = [IO.Path]::GetFullPath($RecordRoot).TrimEnd('\')
if (-not $recordFull.StartsWith('E:\IFOV\agent\twincat_cleanup_', [StringComparison]::OrdinalIgnoreCase)) {
    throw 'Records must stay inside the explicitly scoped workspace cleanup folder.'
}
New-Item -ItemType Directory -Path $recordFull -Force | Out-Null

function Get-TwinCATProducts {
    $paths = @('HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
               'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*',
               'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*')
    Get-ItemProperty -Path $paths -ErrorAction SilentlyContinue |
        Where-Object { $_.DisplayName -match '^Beckhoff TwinCAT(?: |$)' -and $_.Publisher -match '^Beckhoff' } |
        Select-Object DisplayName, DisplayVersion, Publisher, PSChildName, PSPath, UninstallString, WindowsInstaller
}

function Save-Json($Value, [string]$Name) {
    ConvertTo-Json -InputObject $Value -Depth 8 | Set-Content -LiteralPath (Join-Path $recordFull $Name) -Encoding UTF8
}

$cleanupRoots = @(
    'C:\TwinCAT',
    'C:\ProgramData\Beckhoff',
    'C:\ProgramData\TwinCAT PLC Control',
    'C:\ProgramData\TwinCAT Safety',
    'C:\Users\zhangruisong\Documents\TcXaeShell',
    'C:\Users\zhangruisong\AppData\Local\Beckhoff',
    'C:\Users\zhangruisong\AppData\Local\BeckhoffSetupCache',
    'C:\Users\zhangruisong\AppData\Local\TwinCAT Installations',
    'C:\Users\zhangruisong\AppData\Roaming\Beckhoff'
)
$registryRoots = @(
    'HKLM:\SOFTWARE\WOW6432Node\Beckhoff\TwinCAT3',
    'HKLM:\SOFTWARE\WOW6432Node\Beckhoff\TwinCAT3 Functions',
    'HKCU:\SOFTWARE\Beckhoff\TcXaeShell'
)

function Assert-ScopedTree([string]$Path) {
    $full = [IO.Path]::GetFullPath($Path).TrimEnd('\')
    if ($cleanupRoots -notcontains $full) { throw ('Not an approved exact cleanup root: '+$full) }
    if (-not $full.StartsWith('C:\', [StringComparison]::OrdinalIgnoreCase)) { throw 'Only named C-drive roots are allowed.' }
    if (-not (Test-Path -LiteralPath $full)) { return $full }
    $resolved = (Resolve-Path -LiteralPath $full).ProviderPath.TrimEnd('\')
    if ($resolved -ne $full) { throw ('Resolved path differs from approved path: '+$resolved) }
    $item = Get-Item -LiteralPath $full -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw ('Reparse root: '+$full) }
    $links = @(Get-ChildItem -LiteralPath $full -Force -Recurse -ErrorAction Stop |
               Where-Object { $_.Attributes -band [IO.FileAttributes]::ReparsePoint })
    if ($links.Count -gt 0) { throw ('Reparse entry found; no recursive delete permitted: '+$links[0].FullName) }
    return $full
}

function Get-ExactDrivers {
    Get-CimInstance Win32_SystemDriver -ErrorAction Stop |
        Where-Object { $_.Name -in @('TcEther','TcRteFilter','tcvirtualmpbus','tcvirtualmp','TcCnc','TcRTime','TcRTimeUm') } |
        Select-Object Name, State, StartMode, PathName
}

if ($Mode -eq 'Audit' -or $Mode -eq 'Verify') {
    $products = @(Get-TwinCATProducts)
    $roots = @(foreach ($path in $cleanupRoots) {
        if (Test-Path -LiteralPath $path) {
            $files = @(Get-ChildItem -LiteralPath $path -File -Force -Recurse -ErrorAction SilentlyContinue)
            [PSCustomObject]@{Path=$path;Files=$files.Count;Bytes=($files | Measure-Object Length -Sum).Sum}
        }
    })
    $drivers = @(Get-ExactDrivers)
    $ssc = Test-Path -LiteralPath 'C:\Program Files (x86)\Beckhoff\EtherCAT Slave Stack Code Tool\SSC Tool.exe'
    $sscFolder = Test-Path -LiteralPath 'C:\Program Files (x86)\Beckhoff\EtherCAT Slave Stack Code Tool'
    $result = [PSCustomObject]@{Time=(Get-Date).ToString('o');Mode=$Mode;Products=$products;Roots=$roots;Drivers=$drivers;SscFolderPreserved=$sscFolder;SscExeAtDefaultName=$ssc}
    Save-Json $result ($Mode.ToLowerInvariant()+'.json')
    [PSCustomObject]@{Mode=$Mode;ProductCount=$products.Count;RootCount=$roots.Count;RootMiB=[Math]::Round(($roots | Measure-Object Bytes -Sum).Sum/1MB,1);Drivers=$drivers;SscFolderPreserved=$sscFolder} | ConvertTo-Json -Depth 5
    exit 0
}

if ($Mode -eq 'Backup') {
    $zipPath = Join-Path $recordFull 'legacy_projects_and_config.zip'
    if (Test-Path -LiteralPath $zipPath) { throw 'Backup already exists; keep it unchanged.' }
    $backupRoots = @('C:\TwinCAT', 'C:\Users\zhangruisong\Documents\TcXaeShell',
        'C:\ProgramData\Beckhoff\MultiuserRepository','C:\ProgramData\Beckhoff\Tc3ScopeServer',
        'C:\ProgramData\TwinCAT PLC Control','C:\ProgramData\TwinCAT Safety')
    Add-Type -AssemblyName System.IO.Compression
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $stream = [IO.File]::Open($zipPath, [IO.FileMode]::CreateNew)
    $archive = New-Object IO.Compression.ZipArchive($stream, [IO.Compression.ZipArchiveMode]::Create, $false)
    $entries = New-Object 'System.Collections.Generic.List[object]'
    try {
        foreach ($root in $backupRoots) {
            if (-not (Test-Path -LiteralPath $root)) { continue }
            foreach ($file in Get-ChildItem -LiteralPath $root -File -Recurse -Force -ErrorAction Stop) {
                $entry = 'C/'+$file.FullName.Substring(3).Replace('\','/')
                [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive, $file.FullName, $entry, [IO.Compression.CompressionLevel]::Optimal) | Out-Null
                $entries.Add([PSCustomObject]@{Source=$file.FullName;Entry=$entry;Bytes=$file.Length;SHA256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash})
            }
        }
    } finally { $archive.Dispose(); $stream.Dispose() }
    Save-Json @($entries.ToArray()) 'backup_files.json'
    $check = [IO.Compression.ZipFile]::OpenRead($zipPath)
    try { if ($check.Entries.Count -ne $entries.Count) { throw 'Backup entry count mismatch.' } } finally { $check.Dispose() }
    $exports = @('HKLM\SOFTWARE\WOW6432Node\Beckhoff\TwinCAT3',
                 'HKLM\SOFTWARE\WOW6432Node\Beckhoff\TwinCAT3 Functions',
                 'HKCU\SOFTWARE\Beckhoff\TcXaeShell')
    $index=0
    foreach ($key in $exports) {
        $index++
        & reg.exe export $key (Join-Path $recordFull ('registry_before_'+$index+'.reg')) /y 2>&1 | Out-File -LiteralPath (Join-Path $recordFull ('registry_export_'+$index+'.log'))
    }
    [PSCustomObject]@{Archive=$zipPath;Files=$entries.Count;Bytes=(Get-Item -LiteralPath $zipPath).Length;SHA256=(Get-FileHash -LiteralPath $zipPath -Algorithm SHA256).Hash} | ConvertTo-Json
    exit 0
}

if ($Mode -eq 'Uninstall') {
    if (-not (Test-Path -LiteralPath (Join-Path $recordFull 'backup_files.json'))) { throw 'Verified backup is required first.' }
    $active = @(Get-Process -ErrorAction SilentlyContinue | Where-Object { $_.ProcessName -match '^(TcSys|TcXae|TcAms|TCATSys|TcPlc|TcRTime|TcPkg)' })
    if ($active.Count -gt 0) { throw 'TwinCAT process is active; inspect before uninstalling.' }
    $products = @(Get-TwinCATProducts | Sort-Object @{Expression={
        if ($_.DisplayName -match 'Drivers Base|NdisDriver|NDIS') { 80 }
        elseif ($_.DisplayName -match 'AdsApi|AdsApiBase|Router') { 90 }
        elseif ($_.DisplayName -match 'XAE Base|XAR Base') { 60 }
        elseif ($_.DisplayName -match 'StandaloneTypesystem|SystemManagerBase|XAE PLC x64$|XAE PLC$') { 50 }
        elseif ($_.DisplayName -match 'PLC Library') { 0 }
        else { 10 }
    }}, DisplayName)
    Save-Json $products 'uninstall_targets.json'
    $msiLogs = Join-Path $recordFull 'msi_logs'
    New-Item -ItemType Directory -Path $msiLogs -Force | Out-Null
    $results = New-Object 'System.Collections.Generic.List[object]'
    $i=0
    foreach ($product in $products) {
        $i++
        $id = [string]$product.PSChildName
        if ($id -notmatch '^\{[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}\}$' -or $product.UninstallString -notmatch '^MsiExec') {
            throw ('Not a validated MSI product: '+$product.DisplayName)
        }
        $suffix = if ($RestoreRemovalRoot) { '_retry' } else { '' }
        $logPath = Join-Path $msiLogs ($id.Trim('{}')+$suffix+'.log')
        Write-Output ('START {0}/{1} {2}' -f $i,$products.Count,$product.DisplayName)
        $args = @('/x', $id, '/qn', '/norestart', 'REBOOT=ReallySuppress', '/L*v', ('"'+$logPath+'"'))
        # A few legacy packages require TC3ROOT even for REMOVE=ALL. Use the
        # already inventoried original installation path, only on explicit retry.
        if ($RestoreRemovalRoot) { $args += 'TC3ROOT=C:\TwinCAT\3.1\' }
        $started = Get-Date
        $process = Start-Process -FilePath 'C:\Windows\System32\msiexec.exe' -ArgumentList $args -WindowStyle Hidden -Wait -PassThru
        $code = $process.ExitCode
        $results.Add([PSCustomObject]@{Product=$product.DisplayName;Id=$id;Code=$code;Seconds=[Math]::Round(((Get-Date)-$started).TotalSeconds,2);Log=$logPath})
        Save-Json @($results.ToArray()) ('uninstall'+$suffix+'_results.json')
        Write-Output ('END   {0}/{1} code={2}' -f $i,$products.Count,$code)
        if ($code -eq 1618) { throw 'Another Windows Installer operation is active; do not compete with it.' }
    }
    $remaining = @(Get-TwinCATProducts)
    Save-Json $remaining 'remaining_products.json'
    [PSCustomObject]@{Attempted=$results.Count;Remaining=$remaining.Count;RestartRequested=@($results.ToArray() | Where-Object { $_.Code -eq 3010 }).Count;Failed=@($results.ToArray() | Where-Object { $_.Code -notin @(0,1605,1614,3010) })} | ConvertTo-Json -Depth 5
    exit 0
}

if ($Mode -eq 'Cleanup') {
    if (-not (Test-Path -LiteralPath (Join-Path $recordFull 'backup_files.json'))) { throw 'Verified backup is required first.' }
    $remaining = @(Get-TwinCATProducts)
    if ($remaining.Count -gt 0) { throw ('Native TwinCAT MSI uninstall is incomplete: '+$remaining.Count) }
    $removed = New-Object 'System.Collections.Generic.List[object]'
    foreach ($path in $cleanupRoots) {
        if (Test-Path -LiteralPath $path) {
            $full = Assert-ScopedTree $path
            $before = Get-ChildItem -LiteralPath $full -File -Recurse -Force | Measure-Object Length -Sum
            Remove-Item -LiteralPath $full -Recurse -Force -ErrorAction Stop
            $removed.Add([PSCustomObject]@{Path=$full;Files=$before.Count;Bytes=$before.Sum;Absent=(-not (Test-Path -LiteralPath $full))})
            Save-Json @($removed.ToArray()) 'removed_roots.json'
            Write-Output ('REMOVED '+$full)
        }
    }
    foreach ($key in $registryRoots) {
        if (Test-Path -LiteralPath $key) { Remove-Item -LiteralPath $key -Recurse -Force; Write-Output ('REMOVED '+$key) }
    }
    Write-Output 'Residual cleanup complete. SSC and ET9300 were excluded.'
}
