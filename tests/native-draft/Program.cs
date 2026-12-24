using SkyPilot.Daily.Desktop;
using System.Security.Cryptography;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using Microsoft.Win32.SafeHandles;

if(!OperatingSystem.IsLinux()||RuntimeInformation.ProcessArchitecture!=Architecture.X64)return 77;
int count=0;
void Assert(bool value,string label){if(!value)throw new Exception(label);count++;}
static JsonElement Body(NativeDraftHandoff.Reply r)=>JsonSerializer.SerializeToElement(r.Body);
static string Id(NativeDraftHandoff.Reply r)=>Body(r).GetProperty("reviewId").GetString()!;
var fake=new Fixture();using var service=new NativeDraftHandoff(fake,new Clock());
var clock=new Clock();using var timed=new NativeDraftHandoff(fake,clock);
long epoch=service.Epoch;
foreach(var bad in new[]{null,""," \t\r\n","\u0000hi","hi\u001b","hi\u202e",new string('x',8001),"\ud800"})
    Assert(service.Prepare(epoch,bad).Status==400,"refused invalid text");
Assert(fake.Receipts==0&&!fake.FolderExists,"no file before review");
var review=service.Prepare(epoch,"会议 \u2603 😀\r\n写草稿\t即可");
Assert(review.Status==200,"prepare successful");
var id=Id(review);
Assert(!Body(review).TryGetProperty("text",out _)&&id.Length==32,"opaque review");
Assert(service.Prepare(epoch,"second").Status==409&&!fake.FolderExists,"no pre-confirm write or displacement");
Assert(service.Cancel(new string('0',32)).Status==409&&service.Commit(new string('0',32)).Status==409,"wrong IDs no op");
Assert(service.Cancel(id).Status==200&&service.Commit(id).Status==409&&!fake.FolderExists,"cancel one shot");
id=Id(service.Prepare(epoch,new string('x',7998)+"😀"));service.Stop();
Assert(service.Commit(id).Status==409&&service.Prepare(epoch,"stale").Status==409&&!fake.FolderExists,"stop race cannot resurrect");
id=Id(timed.Prepare(timed.Epoch,"expires"));clock.Advance(60);
Assert(timed.Commit(id).Status==409&&!fake.FolderExists,"strict expiry");
fake.IsAvailable=false;Assert(service.Prepare(service.Epoch,"nothing").Status==503,"disabled");
fake.IsAvailable=true;id=Id(service.Prepare(service.Epoch,"decline"));fake.IsAvailable=false;
Assert(service.Commit(id).Status==503&&service.Commit(id).Status==409&&!fake.FolderExists,"eligibility lost before writing");
fake.IsAvailable=true;
const string draft="会议 🍵 \t\r\nKeep literal $(not-a-command) <i>no formatting</i>.";
id=Id(service.Prepare(service.Epoch,draft));
var calls=Enumerable.Range(0,32).AsParallel().Select(_=>service.Commit(id)).ToArray();
Assert(calls.Count(x=>x.Status==200)==1&&calls.Count(x=>x.Status==409)==31&&fake.Receipts==1,"32 confirms one dispatch");
var good=Body(calls.Single(x=>x.Status==200));Assert(good.GetProperty("dispatchRequested").GetBoolean()&&!good.GetProperty("windowVerified").GetBoolean(),"not a GUI result");
var first=Directory.GetFiles(fake.Dir).Single();
Assert(good.GetProperty("basename").GetString()==Path.GetFileName(first),"created-only basename receipt, no full path");
Assert(File.ReadAllBytes(first).SequenceEqual(Encoding.UTF8.GetBytes(draft)),"exact UTF-8 and line endings; no BOM");
Assert((int)File.GetUnixFileMode(first)==0x180&&(int)File.GetUnixFileMode(fake.Dir)==0x1c0,"0600/0700");
File.WriteAllText(first,"human-edited!");service.Stop();Assert(File.ReadAllText(first)=="human-edited!","stop preserves user changes");
fake.FailLaunch=true;
id=Id(service.Prepare(service.Epoch,"keep on failure"));var partial=service.Commit(id);
Assert(partial.Status==503&&Body(partial).GetProperty("fileCreated").GetBoolean()&&!Body(partial).GetProperty("dispatchRequested").GetBoolean()
    &&service.Commit(id).Status==409&&Directory.GetFiles(fake.Dir).Length==2,"dispatch failure retains copy; no replay");
Assert(File.ReadAllText(Path.Combine(fake.Dir,Body(partial).GetProperty("basename").GetString()!))=="keep on failure","partial receipt locates exact retained copy");
fake.FailLaunch=false;
for(int i=0;i<6;i++)Assert(service.Commit(Id(service.Prepare(service.Epoch,"quota sample "+i))).Status==200,"quota sample");
Assert(service.Prepare(service.Epoch,"ninth").Status==429&&!Body(service.Status()).GetProperty("available").GetBoolean(),"quota includes created but failed dispatch");
Assert(!Directory.GetFiles(fake.Dir).Any(p=>Path.GetFileName(p).StartsWith(".")),"no unpublished debris on normal operations");
Assert(File.ReadAllText(first)=="human-edited!","never deletes or overwrites human edit");
using(var attacks=new Fixture()){
    Directory.CreateDirectory(attacks.Target);File.WriteAllText(Path.Combine(attacks.Target,"sentinel"),"unchanged");
    Directory.CreateSymbolicLink(attacks.Dir,attacks.Target);
    var r=attacks.WriteAndRequest([0x31]);Assert(!r.Created&&!r.Requested&&File.ReadAllText(Path.Combine(attacks.Target,"sentinel"))=="unchanged","reject destination symlink");
    Directory.Delete(attacks.Dir);File.WriteAllText(attacks.Dir,"not a directory");r=attacks.WriteAndRequest([0x31]);
    Assert(!r.Created&&File.ReadAllText(attacks.Dir)=="not a directory","reject non-directory");
    File.Delete(attacks.Dir);Directory.CreateDirectory(attacks.Dir);File.SetUnixFileMode(attacks.Dir,(UnixFileMode)0x1ed);
    Assert(!attacks.WriteAndRequest([0x31]).Created,"reject destination 0755");File.SetUnixFileMode(attacks.Dir,(UnixFileMode)0x1c0);
    string name=new string('a',32);attacks.NextId=()=>name;
    var collision=Path.Combine(attacks.Dir,"Draft-"+name+".txt");File.WriteAllText(collision,"do not replace");
    Assert(!attacks.WriteAndRequest([0x32]).Created&&File.ReadAllText(collision)=="do not replace"&&Directory.GetFiles(attacks.Dir).Length==1,"no replace and cleanup");
    File.Delete(collision);File.CreateSymbolicLink(collision,Path.Combine(attacks.Target,"sentinel"));
    Assert(!attacks.WriteAndRequest([0x33]).Created&&File.ReadAllText(Path.Combine(attacks.Target,"sentinel"))=="unchanged","reject existing visible symlink");
    File.Delete(collision);var stage=Path.Combine(attacks.Dir,".pending-"+name);File.CreateSymbolicLink(stage,Path.Combine(attacks.Target,"sentinel"));
    Assert(!attacks.WriteAndRequest([0x34]).Created&&new FileInfo(stage).LinkTarget!=null,"exclusive open cannot replace or delete unowned stage");
}
Assert(MousepadDraftLocal.TrustedEditorMetadata(0,0x81ed),"root-owned typed executable accepted");
foreach(var unsafeMeta in new (uint Owner,ushort Mode)[]{(1000,0x81ed),(0,0x81fd),(0,0x81ef),(0,0x89ed),(0,0xa1ed),(0,0x81a4)})
    Assert(!MousepadDraftLocal.TrustedEditorMetadata(unsafeMeta.Owner,unsafeMeta.Mode),"untrusted editor metadata refused");
Assert(MousepadDraftLocal.KnownLocalHomeFs(0xef53)&&!MousepadDraftLocal.KnownLocalHomeFs(0x6969)&&!MousepadDraftLocal.KnownLocalHomeFs(0x1021994),"local fixed mount policy, no network/volatile home");
string syntheticPath=Path.Combine(fake.Dir,"Draft-"+new string('2',32)+".txt");
Environment.SetEnvironmentVariable("SKYPILOT_SYNTHETIC_SENTINEL","NEVER-INHERIT");
var child=MousepadDraftLocal.CreateStart(syntheticPath,new Dictionary<string,string>{{"HOME",fake.Home},{"LANG","C.UTF-8"}});
Assert(child.FileName=="/usr/bin/mousepad"&&!child.UseShellExecute&&child.ArgumentList.Count==1&&child.ArgumentList[0]==syntheticPath,"fixed program and single argument");
Assert(child.Environment.Count==2&&!child.Environment.ContainsKey("SKYPILOT_SYNTHETIC_SENTINEL"),"clean child environment");
Environment.SetEnvironmentVariable("SKYPILOT_DESKTOP_CONTROL",null);var real=new MousepadDraftLocal();
Assert(!real.Available()&&!real.WriteAndRequest(Encoding.UTF8.GetBytes("not written")).Created,"unopted production path makes no file");
fake.Dispose();Console.WriteLine($"{count} assertions passed (8 reviewed synthetic copies, injected dispatch only; no OS launch).");return 0;

sealed class Clock:TimeProvider{
    private long ticks;
    public override long TimestampFrequency=>1000;
    public override long GetTimestamp()=>Interlocked.Read(ref ticks);
    public void Advance(int seconds)=>Interlocked.Add(ref ticks,seconds*1000);
}
sealed class Fixture:NativeDraftHandoff.ILocal,IDisposable{
    [DllImport("libc")]private static extern uint geteuid();
    [DllImport("libc")]private static extern int open(string name,int flags);
    public readonly string Home=Directory.CreateTempSubdirectory("skypilot-synthetic-handoff-").FullName;
    public string Target=>Path.Combine(Home,"synthetic-target");
    public string Dir=>Path.Combine(Home,"SkyPilot-Drafts");
    public bool FolderExists=>Directory.Exists(Dir);
    public bool IsAvailable=true,FailLaunch;
    public int Receipts;
    public Func<string> NextId=()=>Convert.ToHexStringLower(RandomNumberGenerator.GetBytes(16));
    public bool Available()=>IsAvailable;
    public NativeDraftHandoff.WriteOutcome WriteAndRequest(byte[] bytes){
        using var h=new SafeFileHandle((IntPtr)open(Home,0x10000|0x20000|0x80000),true);
        return MousepadDraftLocal.Publish(h,geteuid(),bytes,NextId,(inode,name)=>{
            Interlocked.Increment(ref Receipts);if(FailLaunch)throw new IOException("synthetic dispatch failure");return true;
        });
    }
    public void Dispose()=>Directory.Delete(Home,true);
}
