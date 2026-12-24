using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Microsoft.Win32.SafeHandles;

namespace SkyPilot.Daily.Desktop;

// Nothing in this API interprets a model response, path, program, command, or URL.
// Capabilities are minted only by the reviewed-text route, within the guarded local session.
internal sealed class NativeDraftHandoff : IDisposable
{
    internal const string Destination="Mousepad · ~/SkyPilot-Drafts/（新建 .txt）";
    internal const int Units=8000, LifetimeSeconds=60, MaxFiles=8;
    internal sealed record Reply(int Status,object Body);
    internal sealed record WriteOutcome(bool Created,bool Requested,string? Basename=null);
    internal interface ILocal { bool Available(); WriteOutcome WriteAndRequest(byte[] bytes); }
    private sealed record Intent(string Id,byte[] Bytes,long Start);
    private readonly object gate=new();
    private readonly ILocal local;
    private readonly TimeProvider clock;
    private readonly ITimer sweep;
    private Intent? intent;
    private long generation;
    private bool disposed;
    private int created;
    internal NativeDraftHandoff():this(new MousepadDraftLocal(),TimeProvider.System){}
    internal NativeDraftHandoff(ILocal local,TimeProvider clock){
        this.local=local;this.clock=clock;
        sweep=clock.CreateTimer(_=>{lock(gate)Expire();},null,TimeSpan.FromSeconds(1),TimeSpan.FromSeconds(1));
    }
    internal long Epoch{get{lock(gate)return generation;}}
    private void Drop(){if(intent!=null)CryptographicOperations.ZeroMemory(intent.Bytes);intent=null;}
    private void Expire(){if(intent!=null&&clock.GetElapsedTime(intent.Start)>=TimeSpan.FromSeconds(LifetimeSeconds))Drop();}
    private static bool IsText(string? text){
        if(string.IsNullOrWhiteSpace(text)||text.Length>Units)return false;
        return !text.Any(c=>(char.IsControl(c)&&c is not ('\r' or '\n' or '\t'))
             ||c is '\u061c' or '\u200e' or '\u200f' or >= '\u202a' and <= '\u202e' or >= '\u2066' and <= '\u2069');
    }
    internal static Reply Bad(string error,int status=400,string code="invalid_request")=>new(status,
        new{ok=false,error,code,fileCreated=false,dispatchRequested=false,windowVerified=false,destination=Destination});
    private const string Disabled="需要已启用 --desktop 的普通用户本地图形会话、可验证的系统 Mousepad 和安全的本机目录。";
    internal Reply Status(){lock(gate){
        Expire(); bool quota=created<MaxFiles;
        bool available=!disposed&&quota&&local.Available();
        return new(200,new{ok=true,available,destination=Destination,reason=available?"":quota?Disabled:"本次运行的 8 份副本额度已满。"});
    }}
    internal Reply Prepare(long epoch,string? text){lock(gate){
        Expire();
        if(disposed||epoch!=generation)return Bad("已停止，请重新预览。",409);
        if(!IsText(text))return Bad("请输入 1–8000 个 UTF-16 单元的非空纯文字；不含不可见控制符或双向控制符。");
        if(intent!=null)return Bad("已有一份待确认的预览，请取消或等待过期。",409);
        if(created>=MaxFiles)return Bad("本次运行的 8 份副本额度已满。",429);
        if(!local.Available())return Bad(Disabled,503,"destination_unavailable");
        byte[] bytes;
        try{bytes=new UTF8Encoding(false,true).GetBytes(text!);}catch(EncoderFallbackException){return Bad("文字不是有效的 Unicode。");}
        string id=Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16));
        intent=new(id,bytes,clock.GetTimestamp());
        return new(200,new{ok=true,reviewId=id,destination=Destination,expiresInSeconds=LifetimeSeconds});
    }}
    private bool Matches(string? id)=>id is {Length:32}&&intent!=null&&string.Equals(intent.Id,id,StringComparison.Ordinal);
    internal Reply Cancel(string? id){lock(gate){
        Expire();if(!Matches(id))return Bad("预览已过期、取消或使用。",409,"review_invalid");
        Drop();return new(200,new{ok=true,cancelled=true});
    }}
    internal Reply Commit(string? id){lock(gate){
        Expire();if(!Matches(id))return Bad("预览已过期、取消或使用。",409,"review_invalid");
        byte[] bytes=intent!.Bytes;intent=null; // Before checking or writing anything; never re-arm.
        try{
            if(created>=MaxFiles||!local.Available())return Bad(Disabled,503,"destination_unavailable");
            var r=local.WriteAndRequest(bytes);
            if(r.Created)created++;
            if(!r.Created)return Bad("未能创建副本；没有发出编辑器请求。",503,"create_failed");
            string? basename=r.Basename is {Length:42} name && Regex.IsMatch(name,@"\ADraft-[a-f0-9]{32}\.txt\z")?name:null;
            if(!r.Requested)return new(503,new{ok=false,code="created_not_dispatched",error="已创建副本；未能发出编辑器请求。请在草稿目录查看，勿重复提交。",
                fileCreated=true,dispatchRequested=false,windowVerified=false,destination=Destination,basename});
            return new(200,new{ok=true,fileCreated=true,dispatchRequested=true,windowVerified=false,destination=Destination,basename});
        }finally{CryptographicOperations.ZeroMemory(bytes);}
    }}
    internal void Stop(){lock(gate){generation++;Drop();}}
    public void Dispose(){lock(gate){disposed=true;generation++;Drop();}sweep.Dispose();}
}

internal sealed class MousepadDraftLocal:NativeDraftHandoff.ILocal
{
    private const string Root="/", Editor="/usr/bin/mousepad", Folder="SkyPilot-Drafts";
    private const int Dir=0x10000,NoFollow=0x20000,CloseExec=0x80000,PathOnly=0x200000,
        Create=0x40,Exclusive=0x80,Write=1,NoReplace=1,EmptyPath=0x1000,Working=-100;
    private const ushort Type=0xf000,Regular=0x8000,DirectoryKind=0x4000,SocketKind=0xc000;
    private const uint Basic=0x7ff;
    private const int Missing=2,Exists=17;
    [StructLayout(LayoutKind.Explicit,Size=256)] private struct Stat {
        [FieldOffset(0)] public uint Mask;[FieldOffset(16)] public uint Nlink;[FieldOffset(20)] public uint Uid;
        [FieldOffset(28)] public ushort Mode;[FieldOffset(32)] public ulong Ino;
        [FieldOffset(136)] public uint DevMajor;[FieldOffset(140)] public uint DevMinor;
    }
    // Linux x86-64 glibc; production rejects unsupported platforms before any native call.
    [StructLayout(LayoutKind.Sequential)] private struct Passwd { public IntPtr Name,Password;public uint Uid,Gid;public IntPtr Gecos,Home,Shell;}
    [StructLayout(LayoutKind.Explicit,Size=256)] private struct Space{
        [FieldOffset(8)]public ulong Fragment;[FieldOffset(32)]public ulong Available;
    }
    [DllImport("libc",SetLastError=true)]private static extern int openat(int dir,string name,int flags,uint mode=0);
    [DllImport("libc",SetLastError=true)]private static extern int mkdirat(int dir,string name,uint mode);
    [DllImport("libc",SetLastError=true)]private static extern int statx(int dir,string name,int flags,uint mask,out Stat stat);
    [DllImport("libc",SetLastError=true)]private static extern int renameat2(int fromDir,string from,int toDir,string to,uint flags);
    [DllImport("libc",SetLastError=true)]private static extern int unlinkat(int dir,string name,int flags);
    [DllImport("libc",SetLastError=true)]private static extern int fsync(int fd);
    [StructLayout(LayoutKind.Explicit,Size=256)] private struct FsKind {[FieldOffset(0)]public long Magic;}
    [DllImport("libc",SetLastError=true)]private static extern int fstatfs(int fd,out FsKind kind);
    [DllImport("libc",SetLastError=true)]private static extern int fstatvfs(int fd,out Space space);
    [DllImport("libc")]private static extern uint geteuid();
    [DllImport("libc")]private static extern uint getuid();
    [DllImport("libc")]private static extern int getpwuid_r(uint uid,out Passwd cursor,IntPtr buffer,nuint size,out IntPtr result);
    private static void Check(bool condition){if(!condition)throw new IOException("Cannot verify local desktop destination.");}
    private static bool Expected(Exception e)=>e is IOException or UnauthorizedAccessException or Win32Exception or
        InvalidOperationException or ArgumentException or EntryPointNotFoundException or DllNotFoundException or NotSupportedException;
    private static int Fd(SafeFileHandle f)=>f.DangerousGetHandle().ToInt32();
    private static SafeFileHandle Wrap(int fd){Check(fd>=0);return new SafeFileHandle((IntPtr)fd,true);}
    private static SafeFileHandle Open(int parent,string name,int flags,uint mode=0)=>Wrap(openat(parent,name,flags|NoFollow|CloseExec,mode));
    private static Stat Meta(SafeFileHandle f){
        Check(statx(Fd(f),"",EmptyPath,Basic,out var st)==0 && (st.Mask&0x10f)==0x10f);return st;
    }
    private static bool Same(Stat a,Stat b)=>a.Ino==b.Ino&&a.DevMajor==b.DevMajor&&a.DevMinor==b.DevMinor;
    private static void TrustedDir(Stat st,uint owner){Check((st.Mode&Type)==DirectoryKind&&st.Uid==owner&&(st.Mode&0x12)==0);}
    private static string[] Parts(string path){
        Check(path.Length is >1 and <=1024 && path[0]=='/'&&!path.Any(char.IsControl));
        var parts=path[1..].Split('/');Check(parts.All(s=>s.Length is >0 and <=255&&s!="."&&s!=".."));return parts;
    }
    // os-owned ancestors, no symlink traversal; only last (e.g. home) may be owned by uid.
    private static SafeFileHandle WalkDir(string path,uint lastOwner){
        var parts=Parts(path);var f=Open(Working,Root,Dir);
        try{
            TrustedDir(Meta(f),0);
            for(int i=0;i<parts.Length;i++){
                var next=Open(Fd(f),parts[i],Dir);f.Dispose();f=next;TrustedDir(Meta(f),i==parts.Length-1?lastOwner:0);
            }return f;
        }catch{f.Dispose();throw;}
    }
    private static string PasswdHome(uint uid){
        byte[] buffer=new byte[32768];var pin=GCHandle.Alloc(buffer,GCHandleType.Pinned);
        try{
            Check(getpwuid_r(uid,out var entry,pin.AddrOfPinnedObject(),(nuint)buffer.Length,out var result)==0&&result!=IntPtr.Zero&&entry.Uid==uid);
            string home=Marshal.PtrToStringUTF8(entry.Home)??"";Parts(home);return home;
        }finally{pin.Free();}
    }
    internal static bool TrustedEditorMetadata(uint owner,ushort mode)=>(mode&Type)==Regular&&owner==0&&(mode&0xc12)==0&&(mode&1)!=0;
    // Conservative local-disk allowlist: no NFS/CIFS/FUSE, remote/ambiguous mounts, overlay, or volatile HOME.
    internal static bool KnownLocalHomeFs(long magic)=>magic is 0xef53 or 0x58465342 or 0x9123683e or 0xf2f52010;
    private static void CheckEditor(){
        using var bin=WalkDir("/usr/bin",0);using var ed=Open(Fd(bin),"mousepad",PathOnly);
        var st=Meta(ed);Check(TrustedEditorMetadata(st.Uid,st.Mode));
    }
    private static bool SocketAt(SafeFileHandle parent,string name,uint uid,bool rootOk=false){
        using var f=Open(Fd(parent),name,PathOnly);var s=Meta(f);
        return (s.Mode&Type)==SocketKind&&(s.Uid==uid||(rootOk&&s.Uid==0));
    }
    private static Dictionary<string,string> DesktopEnv(string home,SafeFileHandle homeFd,uint uid){
        string runtime="/run/user/"+uid.ToString(System.Globalization.CultureInfo.InvariantCulture);
        Check(Environment.GetEnvironmentVariable("XDG_RUNTIME_DIR")==runtime);
        using var run=WalkDir(runtime,uid);Check((Meta(run).Mode&0xfff)==0x1c0);
        var env=new Dictionary<string,string>{{"HOME",home},{"PATH","/usr/bin:/bin"},{"LANG","C.UTF-8"},{"XDG_RUNTIME_DIR",runtime}};
        var bus=Environment.GetEnvironmentVariable("DBUS_SESSION_BUS_ADDRESS");
        if(!string.IsNullOrEmpty(bus)){Check(bus=="unix:path="+runtime+"/bus"&&SocketAt(run,"bus",uid));env["DBUS_SESSION_BUS_ADDRESS"]=bus;}
        var way=Environment.GetEnvironmentVariable("WAYLAND_DISPLAY");
        if(DesktopLaunch.Graphical(null,way)&&SocketAt(run,way!,uid)){
            env["WAYLAND_DISPLAY"]=way!;env["GDK_BACKEND"]="wayland";return env;
        }
        var display=Environment.GetEnvironmentVariable("DISPLAY");Check(DesktopLaunch.Graphical(display,null));
        string number=display![1..].Split('.')[0];
        using var root=Open(Working,Root,Dir);TrustedDir(Meta(root),0);
        using var tmp=Open(Fd(root),"tmp",Dir);using var pool=Open(Fd(tmp),".X11-unix",Dir);
        foreach(var st in new[]{Meta(tmp),Meta(pool)})Check((st.Mode&Type)==DirectoryKind&&st.Uid==0&&((st.Mode&0x12)==0||(st.Mode&0x200)!=0));
        Check(SocketAt(pool,"X"+number,uid,true));
        string? auth=Environment.GetEnvironmentVariable("XAUTHORITY");
        if(string.IsNullOrEmpty(auth))auth=home+"/.Xauthority";
        SafeFileHandle baseFd;string token;
        if(auth==home+"/.Xauthority"){baseFd=homeFd;token=".Xauthority";}
        else{Check(auth.StartsWith(runtime+"/",StringComparison.Ordinal));baseFd=run;token=auth[(runtime.Length+1)..];
            Check(Regex.IsMatch(token,@"\A[A-Za-z0-9_.-]{1,128}\z")&&token!="."&&token!="..");}
        using var a=Open(Fd(baseFd),token,PathOnly);var aMeta=Meta(a);
        Check((aMeta.Mode&Type)==Regular&&aMeta.Uid==uid&&(aMeta.Mode&0x3f)==0);
        env["DISPLAY"]=display;env["XAUTHORITY"]=auth;env["GDK_BACKEND"]="x11";return env;
    }
    private static (string Home,uint Uid,SafeFileHandle HomeFd,Dictionary<string,string> Env) Context(){
        Check(OperatingSystem.IsLinux()&&RuntimeInformation.ProcessArchitecture==Architecture.X64&&DesktopLaunch.Enabled);
        var uid=geteuid();Check(uid!=0&&uid==getuid());string home=PasswdHome(uid);CheckEditor();
        var fd=WalkDir(home,uid);try{
            Check(fstatfs(Fd(fd),out var fs)==0&&KnownLocalHomeFs(fs.Magic));
            return(home,uid,fd,DesktopEnv(home,fd,uid));
        }catch{fd.Dispose();throw;}
    }
    private static bool CheckSpace(SafeFileHandle fd)=>fstatvfs(Fd(fd),out var s)==0&&s.Fragment>0&&s.Available>(1024UL*1024)/s.Fragment;
    private static SafeFileHandle? OpenDrafts(SafeFileHandle home,uint uid,bool create){
        int h=Fd(home),fd=openat(h,Folder,Dir|NoFollow|CloseExec);
        if(fd<0&&Marshal.GetLastPInvokeError()==Missing){
            if(!create)return null;
            if(mkdirat(h,Folder,0x1c0)!=0)Check(Marshal.GetLastPInvokeError()==Exists);
            fd=openat(h,Folder,Dir|NoFollow|CloseExec);
        }
        var f=Wrap(fd);try{var s=Meta(f);var hmeta=Meta(home);Check(s.DevMinor==hmeta.DevMinor&&s.DevMajor==hmeta.DevMajor);Check((s.Mode&Type)==DirectoryKind&&s.Uid==uid&&(s.Mode&0xfff)==0x1c0);return f;}
        catch{f.Dispose();throw;}
    }
    public bool Available(){
        try{
            var ctx=Context();using var home=ctx.HomeFd;using var dir=OpenDrafts(home,ctx.Uid,false);
            return (dir!=null||(Meta(home).Mode&0xc0)==0xc0)&&CheckSpace(dir??home);
        }catch(Exception e) when(Expected(e)){return false;}
    }
    private static bool Dispatch(string path,Dictionary<string,string> env){
        var psi=CreateStart(path,env);
        using var child=Process.Start(psi);return child!=null;
    }
    internal static ProcessStartInfo CreateStart(string path,IReadOnlyDictionary<string,string> env){
        var psi=new ProcessStartInfo{FileName=Editor,WorkingDirectory="/",UseShellExecute=false,CreateNoWindow=true};
        psi.Environment.Clear();foreach(var (k,v) in env)psi.Environment[k]=v;psi.ArgumentList.Add(path);return psi;
    }
    public NativeDraftHandoff.WriteOutcome WriteAndRequest(byte[] bytes){
        try{
            var ctx=Context();using var home=ctx.HomeFd;
            return Publish(home,ctx.Uid,bytes,()=>Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16)),(folderStat,fileStat,name)=>{
                var again=Context();using var checkHome=again.HomeFd;
                Check(ctx.Home==again.Home&&Same(Meta(checkHome),Meta(home)));
                using var checkedDir=OpenDrafts(checkHome,ctx.Uid,false);Check(checkedDir!=null&&Same(folderStat,Meta(checkedDir)));
                using var checkedFile=Open(Fd(checkedDir!),name,PathOnly);Check(Same(fileStat,Meta(checkedFile)));
                return Dispatch(Path.Combine(ctx.Home,Folder,name),again.Env);
            });
        }catch(Exception e) when(Expected(e)){return new(false,false);}
    }
    // The synthetic fixture injects a private directory FD and fake dispatch only; not configurable by requests/environment.
    internal static NativeDraftHandoff.WriteOutcome Publish(SafeFileHandle home,uint uid,byte[] bytes,Func<string> next,
        Func<ulong,string,bool> fixtureDispatch) => Publish(home,uid,bytes,next,(dir,file,name)=>fixtureDispatch(file.Ino,name));
    private static NativeDraftHandoff.WriteOutcome Publish(SafeFileHandle home,uint uid,byte[] bytes,Func<string> next,
        Func<Stat,Stat,string,bool> launch){
        bool published=false;string? retained=null;
        try{
            Check(CheckSpace(home));
            using var dir=OpenDrafts(home,uid,true)!;int d=Fd(dir);Check(CheckSpace(dir));
            string data=next(),tmpId=next();Check(Regex.IsMatch(data,@"\A[a-f0-9]{32}\z")&&Regex.IsMatch(tmpId,@"\A[a-f0-9]{32}\z"));
            string visible="Draft-"+data+".txt",tmp=".pending-"+tmpId;
            using var f=Open(d,tmp,Create|Exclusive|Write,0x180);
            var before=Meta(f);
            try{
                Check((before.Mode&Type)==Regular&&before.Uid==uid&&(before.Mode&0xfff)==0x180&&before.Nlink==1);
                RandomAccess.Write(f,bytes,0);Check(fsync(Fd(f))==0);
                using var check=Open(d,tmp,PathOnly);Check(Same(before,Meta(check)));
                Check(renameat2(d,tmp,d,visible,NoReplace)==0);published=true;retained=visible;
                Check(fsync(d)==0&&fsync(Fd(home))==0);
                return new(true,launch(Meta(dir),before,visible),retained);
            }finally{
                if(!published){
                    try{using var residue=Open(d,tmp,PathOnly);if(Same(before,Meta(residue)))unlinkat(d,tmp,0);}catch(IOException){}
                }
            }
        }catch(Exception e) when(Expected(e)){return new(published,false,retained);}
    }
}
