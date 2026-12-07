if (-not ('IfovOleMessageFilter' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
[ComImport, Guid("00000016-0000-0000-C000-000000000046"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IIfovMessageFilter {
    [PreserveSig] int HandleInComingCall(int type,IntPtr caller,int ticks,IntPtr info);
    [PreserveSig] int RetryRejectedCall(IntPtr callee,int ticks,int rejectType);
    [PreserveSig] int MessagePending(IntPtr callee,int ticks,int pendingType);
}
public sealed class IfovOleMessageFilter : IIfovMessageFilter {
    [DllImport("ole32.dll")] static extern int CoRegisterMessageFilter(IIfovMessageFilter filter,out IIfovMessageFilter previous);
    private static IfovOleMessageFilter instance;
    private static IIfovMessageFilter previous;
    public static void Register() { instance=new IfovOleMessageFilter(); Marshal.ThrowExceptionForHR(CoRegisterMessageFilter(instance,out previous)); }
    public static void Revoke() { IIfovMessageFilter unused; CoRegisterMessageFilter(previous,out unused); instance=null; }
    public int HandleInComingCall(int type,IntPtr caller,int ticks,IntPtr info) { return 0; }
    public int RetryRejectedCall(IntPtr callee,int ticks,int type) { return (type==1 || type==2) && ticks<45000 ? 100 : -1; }
    public int MessagePending(IntPtr callee,int ticks,int type) { return 2; }
}
'@
}
[IfovOleMessageFilter]::Register()
