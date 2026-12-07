using System;
using System.Collections.Generic;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Threading;
using System.Windows.Forms;
using EnvDTE;
using EnvDTE80;
using TCatSysManagerLib;

public static class IfovXaeBridge {
    [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int reserved,out IRunningObjectTable rot);
    [DllImport("ole32.dll")] static extern int CreateBindCtx(int reserved,out IBindCtx ctx);
    public static DTE2 Find(string wanted) {
        IRunningObjectTable rot; Marshal.ThrowExceptionForHR(GetRunningObjectTable(0,out rot));
        IEnumMoniker e; rot.EnumRunning(out e); IMoniker[] m=new IMoniker[1];
        try { while(e.Next(1,m,IntPtr.Zero)==0) {
            IBindCtx ctx; CreateBindCtx(0,out ctx);
            try { string n; m[0].GetDisplayName(ctx,null,out n);
                if(n==wanted) { object o; rot.GetObject(m[0],out o); return (DTE2)o; }
            } finally { Marshal.ReleaseComObject(ctx); Marshal.ReleaseComObject(m[0]); }
        }} finally { Marshal.ReleaseComObject(e); Marshal.ReleaseComObject(rot); }
        throw new InvalidOperationException("Observed XAE instance is not running: "+wanted);
    }
    static Dictionary<string,object> StatusOf(DTE2 d) {
        return new Dictionary<string,object> {
            {"Solution",d.Solution.FullName},
            {"BuildState",d.Solution.SolutionBuild.BuildState.ToString()},
            {"LastBuildInfo",d.Solution.SolutionBuild.LastBuildInfo}
        };
    }
    public static Dictionary<string,object> Status(string moniker) { return StatusOf(Find(moniker)); }
    public static Dictionary<string,object> NewWindowAndBuild(string solutionPath) {
        if(!File.Exists(solutionPath)) throw new FileNotFoundException("Formal solution was not found.",solutionPath);
        DTE2 d=(DTE2)Activator.CreateInstance(Type.GetTypeFromProgID("TcXaeShell.DTE.15.0",true));
        Console.WriteLine("Created a new XAE instance for the user.");
        d.UserControl=true; d.SuppressUI=false; d.MainWindow.Visible=true; d.MainWindow.Activate();
        Console.WriteLine("New XAE window is visible. Opening the formal solution.");
        ((ITcAutomationSettings)d.GetObject("TcAutomationSettings")).SilentMode=false;
        d.Solution.Open(solutionPath);
        Console.WriteLine("Formal solution opened in the new window.");
        var sys=(ITcSysManager7)d.Solution.Projects.Item(1).Object;
        sys.ConfigurationManager.ActiveTargetPlatform="TwinCAT RT (x64)";
        foreach(SolutionConfiguration2 config in d.Solution.SolutionBuild.SolutionConfigurations)
            if(config.Name=="Release" && config.PlatformName=="TwinCAT RT (x64)") { config.Activate(); break; }
        d.ExecuteCommand("View.ErrorList","");
        d.Solution.SolutionBuild.BuildProject("Release|TwinCAT RT (x64)",d.Solution.Projects.Item(1).FullName,false);
        return new Dictionary<string,object>{{"Solution",solutionPath},{"NewUserWindow",true},
            {"GuiBuildRequested",true},{"HardwareActivated",false}};
    }
    public static Dictionary<string,object> ShowAndBuild(string moniker,string solutionPath,string evidence) {
        DTE2 d=Find(moniker);
        string previous=d.Solution.FullName;
        string bootstrap=Path.GetFullPath(Path.Combine(Path.GetDirectoryName(solutionPath),"..","project","IFOV_Controller.sln"));
        if(!String.Equals(previous,solutionPath,StringComparison.OrdinalIgnoreCase) &&
           !String.Equals(previous,bootstrap,StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("The active solution is not this task's generated project.");
        Console.WriteLine("Saving the task-generated project and reopening the formal solution.");
        d.SuppressUI=false;
        ((ITcAutomationSettings)d.GetObject("TcAutomationSettings")).SilentMode=false;
        d.ExecuteCommand("File.SaveAll","");
        if(!String.Equals(d.Solution.FullName,solutionPath,StringComparison.OrdinalIgnoreCase)) {
            d.Solution.Close(true); d.Solution.Open(solutionPath);
        }
        Console.WriteLine("Formal solution opened in the user window.");
        d.UserControl=true; d.MainWindow.Visible=true; d.MainWindow.Activate();
        var sys=(ITcSysManager7)d.Solution.Projects.Item(1).Object;
        sys.ConfigurationManager.ActiveTargetPlatform="TwinCAT RT (x64)";
        foreach(SolutionConfiguration2 config in d.Solution.SolutionBuild.SolutionConfigurations)
            if(config.Name=="Release" && config.PlatformName=="TwinCAT RT (x64)") { config.Activate(); break; }
        d.ExecuteCommand("View.ErrorList","");
        d.Solution.SolutionBuild.BuildProject("Release|TwinCAT RT (x64)",d.Solution.Projects.Item(1).FullName,false);
        return new Dictionary<string,object>{{"Solution",solutionPath},{"GuiBuildRequested",true},
            {"HardwareActivated",false}};
    }
    public static Dictionary<string,object> Build(string moniker,string solutionPath,string evidence) {
        return BuildOf(Find(moniker),solutionPath,evidence);
    }
    public static Dictionary<string,object> ReadBuild(string moniker,string solutionPath,string evidence) {
        DTE2 d=Find(moniker);
        if(!String.Equals(d.Solution.FullName,solutionPath,StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Do not record a different user solution.");
        if(d.Solution.SolutionBuild.BuildState!=vsBuildState.vsBuildStateDone)
            throw new InvalidOperationException("The native GUI build has not completed.");
        return RecordBuild(d,evidence);
    }
    static Dictionary<string,object> BuildOf(DTE2 d,string solutionPath,string evidence) {
        if(!String.Equals(d.Solution.FullName,solutionPath,StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Do not build a different user solution.");
        Console.WriteLine("Request native project build.");
        d.Solution.SolutionBuild.BuildProject("Release|TwinCAT RT (x64)",d.Solution.Projects.Item(1).FullName,false);
        Console.WriteLine("Native build request returned.");
        DateTime deadline=DateTime.UtcNow.AddSeconds(120);
        do { Application.DoEvents(); System.Threading.Thread.Sleep(100);
            if(DateTime.UtcNow>deadline) throw new TimeoutException("XAE Build status timed out.");
        } while(d.Solution.SolutionBuild.BuildState==vsBuildState.vsBuildStateInProgress);
        return RecordBuild(d,evidence);
    }
    static Dictionary<string,object> RecordBuild(DTE2 d,string evidence) {
        var result=StatusOf(d);
        Console.WriteLine("Native build state complete: "+result["LastBuildInfo"]);
        Directory.CreateDirectory(evidence);
        File.WriteAllText(Path.Combine(evidence,"last_build_info.txt"),result["LastBuildInfo"].ToString());
        var messages=new List<Dictionary<string,object>>();
        ErrorItems items=d.ToolWindows.ErrorList.ErrorItems;
        for(int i=1;i<=items.Count;i++) {
            ErrorItem item=items.Item(i);
            messages.Add(new Dictionary<string,object>{{"Severity",item.ErrorLevel.ToString()},
                {"Description",item.Description},{"File",item.FileName},{"Line",item.Line},{"Project",item.Project}});
        }
        result.Add("Messages",messages); result.Add("HardwareActivated",false);
        Directory.CreateDirectory(evidence);
        foreach(OutputWindowPane pane in d.ToolWindows.OutputWindow.OutputWindowPanes) {
            if(pane.Name=="Build" || pane.Name.IndexOf("TwinCAT",StringComparison.OrdinalIgnoreCase)>=0 || pane.Name.IndexOf("生成",StringComparison.Ordinal)>=0) {
                try {
                    TextDocument doc=pane.TextDocument;
                    string text=doc.StartPoint.CreateEditPoint().GetText(doc.EndPoint);
                    File.WriteAllText(Path.Combine(evidence,"native_build_output.txt"),text,System.Text.Encoding.UTF8);
                } catch(COMException) { /* Some TwinCAT output panes do not expose a TextDocument. */ }
            }
        }
        return result;
    }
    static ITcSmTreeItem FindOrCreate(ITcSysManager sys,string path,ITcSmTreeItem parent,string name,int subType) {
        try { return sys.LookupTreeItem(path); }
        catch(COMException) { return parent.CreateChild(name,subType,"",null); }
    }
    static void CollectNodes(ITcSmTreeItem node,List<ITcSmTreeItem> nodes,int depth) {
        nodes.Add(node);
        if(depth==0) return;
        for(int i=1;i<=node.ChildCount;i++) CollectNodes(node.get_Child(i),nodes,depth-1);
    }
    static string NormalName(string name) { return name.Replace(" ","").Replace("_","").ToUpperInvariant(); }
    static void PrepareOffline(DTE2 d,string evidence) {
        var sys=(ITcSysManager)d.Solution.Projects.Item(1).Object;
        ITcSmTreeItem motion=sys.LookupTreeItem("TINC");
        ITcSmTreeItem nc=null;
        for(int i=1;i<=motion.ChildCount;i++) {
            ITcSmTreeItem child=motion.get_Child(i);
            if(child.Name=="NC_IFOV" || child.Name=="NC_IFOV SAF") { nc=child; break; }
        }
        if(nc==null) nc=motion.CreateChild("NC_IFOV",1,"",null);
        ITcSmTreeItem axes=sys.LookupTreeItem(nc.PathName+"^Axes");
        ITcSmTreeItem axis=FindOrCreate(sys,axes.PathName+"^Axis_X",axes,"Axis_X",1);
        Directory.CreateDirectory(evidence);
        File.WriteAllText(Path.Combine(evidence,"nc_axis.xml"),axis.ProduceXml(true));
        File.WriteAllText(Path.Combine(evidence,"nc_task.xml"),nc.ProduceXml(false));
        var axisNodes=new List<ITcSmTreeItem>(); CollectNodes(axis,axisNodes,3);
        var axisPaths=new List<string>();
        ITcSmTreeItem toPlc=null,fromPlc=null;
        foreach(ITcSmTreeItem node in axisNodes) {
            axisPaths.Add(node.PathName);
            string name=NormalName(node.Name);
            if(name=="NCTOPLC" || name=="TOPLC") toPlc=node;
            if(name=="PLCTONC" || name=="FROMPLC") fromPlc=node;
        }
        // NC's cyclic interface can be owned by the SAF task rather than
        // exposed among the axis children. Resolve the typed endpoints there.
        if(toPlc==null) {
            foreach(string suffix in new[]{"^Axis_X.NcToPlc","^Outputs^Axis_X.NcToPlc","^Outputs^Axis_X.ToPlc"}) {
                try { toPlc=sys.LookupTreeItem(nc.PathName+suffix); break; } catch(COMException) { }
            }
        }
        if(fromPlc==null) {
            foreach(string suffix in new[]{"^Axis_X.PlcToNc","^Inputs^Axis_X.PlcToNc","^Inputs^Axis_X.FromPlc"}) {
                try { fromPlc=sys.LookupTreeItem(nc.PathName+suffix); break; } catch(COMException) { }
            }
        }
        File.WriteAllLines(Path.Combine(evidence,"nc_axis_paths.txt"),axisPaths);
        if(toPlc!=null && fromPlc!=null) {
            string plc="TIPC^IFOV_PLC^IFOV_PLC Instance^";
            sys.LinkVariables(plc+"PlcTask Inputs^GVL_IFOV.Axis.NcToPlc",toPlc.PathName,0,0,0);
            sys.LinkVariables(plc+"PlcTask Outputs^GVL_IFOV.Axis.PlcToNc",fromPlc.PathName,0,0,0);
            File.WriteAllText(Path.Combine(evidence,"nc_link_status.txt"),"Linked AXIS_REF NcToPlc and PlcToNc to offline Axis_X.");
            Console.WriteLine("Linked both AXIS_REF directions to Axis_X.");
        } else {
            File.WriteAllText(Path.Combine(evidence,"nc_link_status.txt"),"NC process interfaces need manual binding; see nc_axis_paths.txt.");
        }
        ITcSmTreeItem rt=sys.LookupTreeItem("TIRT");
        for(int i=1;i<=rt.ChildCount;i++) {
            ITcSmTreeItem task=rt.get_Child(i);
            File.WriteAllText(Path.Combine(evidence,"task_"+i+".xml"),task.ProduceXml(false));
        }
        File.WriteAllText(Path.Combine(evidence,"plc_instance.xml"),sys.LookupTreeItem("TIPC^IFOV_PLC^IFOV_PLC Instance").ProduceXml(true));
        File.WriteAllText(Path.Combine(evidence,"mapping.xml"),((ITcSysManager3)sys).ProduceMappingInfo());
        d.ExecuteCommand("File.SaveAll","");
        Console.WriteLine("Prepared offline NC_IFOV / Axis_X; no drive or physical I/O selected.");
    }
    public static Dictionary<string,object> IsolatedBuild(string solutionPath,string evidence,bool prepareNc) {
        DTE2 d=null;
        try {
            d=(DTE2)Activator.CreateInstance(Type.GetTypeFromProgID("TcXaeShell.DTE.15.0",true));
            Console.WriteLine("Created dedicated XAE Automation instance.");
            d.SuppressUI=true; d.MainWindow.Visible=false; d.UserControl=false;
            d.Solution.Open(solutionPath);
            Console.WriteLine("Opened isolated solution.");
            var settings=(TCatSysManagerLib.ITcAutomationSettings)d.GetObject("TcAutomationSettings");
            settings.SilentMode=true;
            Console.WriteLine("Enabled TwinCAT-specific silent mode.");
            var sys=(TCatSysManagerLib.ITcSysManager7)d.Solution.Projects.Item(1).Object;
            Console.WriteLine("Setting offline target platform.");
            sys.ConfigurationManager.ActiveTargetPlatform="TwinCAT RT (x64)";
            Console.WriteLine("Offline target platform set.");
            if(prepareNc) PrepareOffline(d,evidence);
            var result=BuildOf(d,solutionPath,evidence);
            Console.WriteLine("Isolated build completed: "+result["LastBuildInfo"]);
            return result;
        } finally { if(d!=null) { try { d.Quit(); } catch(Exception e) { Console.WriteLine("Dedicated XAE close: "+e.Message); } } }
    }
}
