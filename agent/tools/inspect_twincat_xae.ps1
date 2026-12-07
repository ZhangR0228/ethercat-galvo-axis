$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'xae_message_filter.ps1')
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class IfovDteRot {
    [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int reserved, out IRunningObjectTable rot);
    [DllImport("ole32.dll")] static extern int CreateBindCtx(int reserved, out IBindCtx ctx);
    public static Dictionary<string, object> GetInstances() {
        IRunningObjectTable rot; Marshal.ThrowExceptionForHR(GetRunningObjectTable(0,out rot));
        IEnumMoniker e; rot.EnumRunning(out e);
        var result = new Dictionary<string, object>(); var m = new IMoniker[1];
        try {
            while (e.Next(1,m,IntPtr.Zero)==0) {
                IBindCtx ctx; CreateBindCtx(0,out ctx);
                try {
                    string name; m[0].GetDisplayName(ctx,null,out name);
                    if(name.StartsWith("!") && (name.Contains("TcXaeShell.DTE") || name.Contains("VisualStudio.DTE"))) {
                        object obj; rot.GetObject(m[0],out obj); result.Add(name,obj);
                    }
                } catch(COMException) {} finally { Marshal.ReleaseComObject(ctx); Marshal.ReleaseComObject(m[0]); }
            }
        } finally { Marshal.ReleaseComObject(e); Marshal.ReleaseComObject(rot); }
        return result;
    }
}
'@
$rows = New-Object 'System.Collections.Generic.List[object]'
foreach($entry in [IfovDteRot]::GetInstances().GetEnumerator()) {
    $dte=$entry.Value
    $projects=New-Object 'System.Collections.Generic.List[object]'
    for($i=1;$i -le $dte.Solution.Projects.Count;$i++) {
        $p=$dte.Solution.Projects.Item($i)
        $projects.Add([PSCustomObject]@{Name=$p.Name;FullName=$p.FullName;Kind=$p.Kind})
    }
    $rows.Add([PSCustomObject]@{Moniker=$entry.Key;Version=$dte.Version;Solution=$dte.Solution.FullName;Saved=$dte.Solution.Saved;Projects=@($projects.ToArray());BuildState=$dte.Solution.SolutionBuild.BuildState;LastBuildInfo=$dte.Solution.SolutionBuild.LastBuildInfo;Status=$dte.StatusBar.Text})
}
ConvertTo-Json -InputObject @($rows.ToArray()) -Depth 5
$classes=[Microsoft.Win32.Registry]::ClassesRoot
$names=@($classes.GetSubKeyNames() | Where-Object { $_ -match '^(TcXaeShell|VisualStudio)\.DTE' })
[PSCustomObject]@{DteProgIds=$names} | ConvertTo-Json
