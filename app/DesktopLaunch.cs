using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;

namespace SkyPilot.Daily.Desktop;

internal sealed record DesktopEntry(string Id,string Label,bool Available);
internal sealed record DesktopChoice(string Id,string Label,string[] Executables,bool HomeArgument=false);
internal sealed record DesktopCommand(string Executable,string[] Args);
internal sealed record DesktopOutcome(string Status,string Message);

internal static class DesktopLaunch
{
    private static readonly DesktopChoice[] Catalog=[
        new("files","文件管理器",["/usr/bin/xdg-open"],true),
        new("editor","文本编辑器",["/usr/bin/gnome-text-editor","/usr/bin/gedit","/usr/bin/kate","/usr/bin/mousepad","/usr/bin/pluma","/usr/bin/xed"]),
        new("calculator","计算器",["/usr/bin/gnome-calculator","/usr/bin/kcalc","/usr/bin/galculator","/usr/bin/mate-calc","/usr/bin/xcalc"]),
        new("settings","系统设置",["/usr/bin/gnome-control-center","/usr/bin/systemsettings","/usr/bin/systemsettings5","/usr/bin/xfce4-settings-manager"])
    ];
    private static readonly string[] GraphicalEnvironment=["HOME","DISPLAY","WAYLAND_DISPLAY","XDG_RUNTIME_DIR",
        "DBUS_SESSION_BUS_ADDRESS","XAUTHORITY","LANG","LC_ALL","XDG_CURRENT_DESKTOP"];
    private static readonly object Gate=new();
    private static long last=-100_000;
    [DllImport("libc")]private static extern uint geteuid();

    internal static bool Graphical(string? x11,string? wayland)=>
        x11 is {Length:>0 and <=28}&&Regex.IsMatch(x11,@"\A:[0-9]+(?:\.[0-9]+)?\z") ||
        wayland is {Length:>0 and <=40}&&Regex.IsMatch(wayland,@"\Awayland-[A-Za-z0-9_-]+\z");

    internal static bool Enabled=>OperatingSystem.IsLinux()&&geteuid()!=0&&Env("SKYPILOT_DESKTOP_CONTROL")=="1"&&
        Graphical(Env("DISPLAY"),Env("WAYLAND_DISPLAY"));

    private static string? Env(string key)=>Environment.GetEnvironmentVariable(key);

    private static bool LocalDirectory(string? value)=>value is {Length:>1 and <=512}
        &&value[0]=='/'&&!value.StartsWith("//",StringComparison.Ordinal)&&!value.Any(char.IsControl)
        &&Path.IsPathFullyQualified(value)&&Directory.Exists(value);

    private static bool Installed(string path)
    {
        if(!OperatingSystem.IsLinux()||!File.Exists(path))return false;
        try{
            string target=File.ResolveLinkTarget(path,true)?.FullName??path;
            if(!(target.StartsWith("/usr/bin/",StringComparison.Ordinal)||target.StartsWith("/usr/lib/",StringComparison.Ordinal)||
               target.StartsWith("/bin/",StringComparison.Ordinal)||target.StartsWith("/lib/",StringComparison.Ordinal)))return false;
            var mode=File.GetUnixFileMode(target);
            return (mode&(UnixFileMode.UserExecute|UnixFileMode.GroupExecute|UnixFileMode.OtherExecute))!=0
                &&(mode&(UnixFileMode.GroupWrite|UnixFileMode.OtherWrite))==0;
        }catch(Exception e) when(e is IOException or UnauthorizedAccessException){return false;}
    }

    internal static DesktopCommand? Resolve(string id,string? home,Func<string,bool> installed)
    {
        if(id is not ("files" or "editor" or "calculator" or "settings"))return null;
        var entry=Catalog.First(x=>x.Id==id);
        if(entry.HomeArgument&&!LocalDirectory(home))return null;
        var path=entry.Executables.FirstOrDefault(installed);
        return path is null?null:new(path,entry.HomeArgument?[home!]:[]);
    }
    internal static DesktopEntry[] Inspect()=>Catalog.Select(e=>new DesktopEntry(e.Id,e.Label,
        Enabled&&Resolve(e.Id,Env("HOME"),Installed) is not null)).ToArray();

    internal static DesktopOutcome Open(string id)
    {
        if(!Enabled)return new("disabled","应用启动未启用：需要在本机图形桌面使用 --desktop 启动。");
        var plan=Resolve(id,Env("HOME"),Installed);
        if(plan is null)return new("unavailable","没有找到已支持的本机应用；不会尝试运行其他命令。");
        lock(Gate){
            if(Environment.TickCount64-last<1200)return new("busy","上一请求刚发出，请稍等。");
            var start=new ProcessStartInfo{FileName=plan.Executable,UseShellExecute=false,
                WorkingDirectory="/",CreateNoWindow=true};
            start.Environment.Clear();
            start.Environment["PATH"]="/usr/bin:/bin";
            foreach(var key in GraphicalEnvironment){
                var value=Env(key);
                if(value is not {Length:>0 and <=1024}||value.Any(char.IsControl))continue;
                if(key=="DBUS_SESSION_BUS_ADDRESS"&&
                    !((value.StartsWith("unix:path=",StringComparison.Ordinal)||value.StartsWith("unix:abstract=",StringComparison.Ordinal))&&!value.Contains(';')))continue;
                if(key=="DISPLAY"&&!Graphical(value,null))continue;
                if(key=="WAYLAND_DISPLAY"&&!Graphical(null,value))continue;
                if((key is "HOME" or "XDG_RUNTIME_DIR")&&!LocalDirectory(value))continue;
                start.Environment[key]=value;
            }
            foreach(var arg in plan.Args)start.ArgumentList.Add(arg);
            try{
                using var child=Process.Start(start);
                if(child is null)return new("error","系统没有接收启动请求。");
                last=Environment.TickCount64;
                return new("started","已向本机发出启动请求；请到桌面查看窗口是否打开。");
            }catch(Exception e) when(e is System.ComponentModel.Win32Exception or IOException or InvalidOperationException){
                return new("error","未能启动应用。SkyPilot 没有重试或改用其他命令。");
            }
        }
    }
}
