using SkyPilot.Daily.Desktop;

void Need(bool condition,string name){
    if(!condition)throw new Exception(name);
    Console.WriteLine("PASS "+name);
}
using var home=new Temp(Directory.CreateTempSubdirectory("sky-desktop-contract-"));
string path=home.Directory.FullName;
var probes=new List<string>();
bool Installed(string candidate){
    probes.Add(candidate);
    return candidate is "/usr/bin/xdg-open" or "/usr/bin/kate" or "/usr/bin/kcalc" or "/usr/bin/xfce4-settings-manager";
}
var paths=new Dictionary<string,string>{
    ["files"]="/usr/bin/xdg-open",["editor"]="/usr/bin/kate",["calculator"]="/usr/bin/kcalc",["settings"]="/usr/bin/xfce4-settings-manager"
};
foreach(var (id,expected) in paths){
    var cmd=DesktopLaunch.Resolve(id,path,Installed);
    Need(cmd?.Executable==expected&&cmd.Args.SequenceEqual(id=="files"?[path]:Array.Empty<string>()),id+" exact fixed fallback and arguments");
}
Need(DesktopLaunch.Resolve("editor",path,_=>false)==null,"no executable if none installed");
probes.Clear();
foreach(string id in new[]{"Editor","editor ","/usr/bin/kate","settings/",""}){
    if(DesktopLaunch.Resolve(id,path,Installed)!=null)throw new Exception("arbitrary id accepted");
}
Need(probes.Count==0,"no candidate probes for arbitrary IDs");
foreach(string? p in new string?[]{null,"relative","//invalid",path+"/missing",path+"\n"}){
    if(DesktopLaunch.Resolve("files",p,Installed)!=null)throw new Exception("bad home accepted");
}
Need(true,"invalid or missing home rejected");
Need(DesktopLaunch.Graphical(":0",null)&&DesktopLaunch.Graphical(":12.4",null)&&DesktopLaunch.Graphical(null,"wayland-fixture_2"),"local syntax accepted");
Need(!DesktopLaunch.Graphical("remote.example:0","/tmp/test")&&!DesktopLaunch.Graphical(":0\n","wayland-")&&
     !DesktopLaunch.Graphical(":0/1",null)&&!DesktopLaunch.Graphical(null,"wayland-"+new string('x',40)),"non-local, malformed and long display rejected");
Environment.SetEnvironmentVariable("SKYPILOT_DESKTOP_CONTROL",null);
Need(!DesktopLaunch.Enabled&&DesktopLaunch.Inspect().All(e=>!e.Available)&&DesktopLaunch.Open("editor").Status=="disabled","outside opt-in exit without spawning");
sealed record Temp(DirectoryInfo Directory):IDisposable { public void Dispose()=>Directory.Delete(); }
