using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
int checks=0;
void Check(bool x,string name){if(!x)throw new Exception(name);checks++;}
async Task Error(Func<Task> fn,int status){try{await fn();throw new Exception("unexpected success");}catch(AiAssistant.Problem e){Check(e.Status==status,"wrong status "+e.Status);}}
async Task Cancel(Func<Task> fn){try{await fn();throw new Exception("unexpected result");}catch(OperationCanceledException){checks++;}}
byte[] card=File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory,"cover-handoff.png"));string b64=Convert.ToBase64String(card);
Check(Convert.ToHexStringLower(SHA256.HashData(card))=="84135871252ad5effcba1b7c0e4d986413ba38037e79513c55f15a43d7660602","fixture digest");
string[] ids=["eng","chi_sim","chi_tra"];var installed=ids.Where(new TesseractLocal().Available).ToArray();bool realAvailable=installed.Length!=0;
var zi=new LocalOcr();var sm=JsonSerializer.SerializeToElement(zi.Status());
Check(sm.GetProperty("ok").GetBoolean()&&sm.GetProperty("available").GetBoolean()==realAvailable,"status");
Check(sm.GetProperty("languages").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(installed),"status languages");
Check((sm.GetProperty("reason").GetString()=="")==realAvailable,"reason");
Check(TesseractLocal.Trusted(0,0x81ed,false,true),"root executable");
foreach(var (uid,mode) in new (uint,ushort)[]{(65534,0x81ed),(1000,0x81ed),(0,0x81ff),(0,0x8bed),(0,0x89ed),(0,0xa1ff),(0,0x41ed),(0,0x81a4)})
    Check(!TesseractLocal.Trusted(uid,mode,false,true),"reject unsafe exe");
Check(TesseractLocal.Trusted(0,0x81a4,false,false),"valid data");
Check(!TesseractLocal.Trusted(0,0x81a6,false,false),"writable data");
Check(!TesseractLocal.Trusted(0,0x41ff,true,false),"writable dir");
Check(!TesseractLocal.Trusted(0,0xa1ed,true,false),"symlink dir");
var si=TesseractLocal.FixedStart("eng");Check(si.FileName=="/usr/bin/tesseract"&&si.WorkingDirectory=="/"&&!si.UseShellExecute&&si.RedirectStandardInput&&si.RedirectStandardError&&si.RedirectStandardOutput,"fixed pipes");
Check(si.ArgumentList.SequenceEqual(new[]{"stdin","stdout","--tessdata-dir","/usr/share/tesseract-ocr/5/tessdata","-l","eng","--psm","6"}),"fixed arguments");
Check(si.Environment.Count==2&&si.Environment["LC_ALL"]=="C"&&si.Environment["OMP_THREAD_LIMIT"]=="1","clean env");
var fake=new Synthetic();using var service=new LocalOcr(fake);
for(int mask=0;mask<8;mask++){
    var picked=ids.Where((v,i)=>(mask&(1<<i))!=0).ToArray();fake.Languages=picked;
    var st=JsonSerializer.SerializeToElement(service.Status());
    Check(st.GetProperty("languages").EnumerateArray().Select(x=>x.GetString()).SequenceEqual(picked)&&st.GetProperty("available").GetBoolean()==(mask!=0),"exact installed subset");
}
fake.Languages=ids;
foreach(var lang in ids)Check(TesseractLocal.FixedStart(lang).ArgumentList[5]==lang,"exact fixed argument");
foreach(var invalid in new[]{"chi_sim+eng","eng+chi_tra","auto","../eng","--version","CHI_SIM","eng ",""}){
    Check(!new TesseractLocal().Available(invalid),"unsupported language not inspected");
    await Error(()=>Task.FromResult(TesseractLocal.FixedStart(invalid)),400);
}
using(var op=service.Begin(default)){
    await Error(()=>Task.FromResult(service.Begin(default)),429);
    await Error(()=>service.ReadAsync("image/png",b64,"chi_sim+eng",op.Token),400);
    await Error(()=>service.ReadAsync("image/gif",b64,"eng",op.Token),400);
    await Error(()=>service.ReadAsync("image/png","Invalid","eng",op.Token),400);
    await Error(()=>service.ReadAsync("image/png",new string('0',AiMedia.EncodedLimit+1),"eng",op.Token),413);
    await Error(()=>service.ReadAsync("image/jpeg",b64,"eng",op.Token),400);
    await Error(()=>service.ReadAsync("image/png",Convert.ToBase64String([..card,0]),"eng",op.Token),400);
    await Error(()=>service.ReadAsync("image/png","iVBORw0KGgoAAAANSUhEUgAAABAAAAAQCAIAAACQkWg2AAAACGFjVEwAAAACAAAAAPONk3AAAAAaZmNUTAAAAAAAAAAQAAAAEAAAAAAAAAAAAAAAAQAAUnMJdAAAABlJREFUeJxj/P//PwMpgIkk1aMaRjUMKQ0AVW0DHT1SIUMAAAAaZmNUTAAAAAEAAAAQAAAAEAAAAAAAAAAAAAAAAQAAyQDjoAAAABRmZEFUAAAAAnicY2AYBaNgFMAAAAMQAAFdPqVsAAAAAElFTkSuQmCC","eng",op.Token),400);
    Check(fake.Count==0,"negative cases should never call adapter");
    string v=await service.ReadAsync("image/png",b64,"eng",op.Token);Check(v=="synthetic OCR"&&fake.Count==1,"fake flow");
    Check(fake.Seen!.All(x=>x==0),"decoded pixels cleared");
    Check(await service.ReadAsync("image/jpeg","/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAAYACADASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD3+iiigAooooAKKKKACiiigD//2Q==","eng",op.Token)=="synthetic OCR","validated synthetic JPEG accepted");
    fake.Value="";Check(await service.ReadAsync("image/png",b64,"eng",op.Token)=="","blank is not a fabricated answer");
    fake.Ready=false;await Error(()=>service.ReadAsync("image/png",b64,"eng",op.Token),503);fake.Ready=true;
    fake.Languages=["chi_sim"];int before=fake.Count;
    await Error(()=>service.ReadAsync("image/png",b64,"eng",op.Token),503);
    await Error(()=>service.ReadAsync("image/png",b64,"chi_tra",op.Token),503);Check(before==fake.Count,"no language fallback");
    await service.ReadAsync("image/png",b64,"chi_sim",op.Token);Check(fake.Last=="chi_sim","explicit simplified");
    fake.Languages=["chi_tra"];await service.ReadAsync("image/png",b64,"chi_tra",op.Token);Check(fake.Last=="chi_tra","explicit traditional");
    fake.Languages=ids;
    fake.Delay=true;var work=service.ReadAsync("image/png",b64,"eng",op.Token);await fake.Started.Task.WaitAsync(TimeSpan.FromSeconds(2));service.Stop();
    await Cancel(()=>work);Check(op.Token.IsCancellationRequested,"Stop cancels worker");
}
using(var reopened=service.Begin(default)){Check(!reopened.Token.IsCancellationRequested,"new lease");}
using(var aborted=new CancellationTokenSource())using(var op=service.Begin(aborted.Token)){aborted.Cancel();await Cancel(()=>service.ReadAsync("image/png",b64,"eng",op.Token));}
service.Dispose();await Error(()=>Task.FromResult(service.Begin(default)),503);
foreach(var lang in ids.Except(installed)){using var op=zi.Begin(default);await Error(()=>zi.ReadAsync("image/png",b64,lang,op.Token),503);}
Check((await TesseractLocal.ReadBoundedAsync(new MemoryStream([1,2,3]),3,default)).SequenceEqual(new byte[]{1,2,3}),"exact cap");
await Error(()=>TesseractLocal.ReadBoundedAsync(new MemoryStream(new byte[4098]),4097,default),422);
if(args is ["--real-synthetic"] or ["--real-synthetic-cjk"]){
    string output=await TesseractLocal.RealSyntheticFixtureOnly(card,default);
    string[] expected=["FICTIONAL / DEMO","Friday cover review","Review the cover draft on Friday.","Owner: not assigned","Release date: not confirmed","SkyPilot / synthetic handoff card"];
    var actual=output.Split('\n',StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries);
    Check(actual.SequenceEqual(expected),"actual OCR vs known six lines");
    using var cancel=new CancellationTokenSource(TimeSpan.FromMilliseconds(60));await Cancel(()=>TesseractLocal.RealSyntheticFixtureOnly(card,cancel.Token));
    Console.WriteLine("Real sole authored PNG: 6/6 lines, 24/24 words; in-flight real recognition cancelled; synthetic-only test seam (not product availability).");
}
else if(args.Length!=0)throw new Exception("unknown test argument");
if(args is ["--real-synthetic-cjk"]){
    string[] sim=["会议交接","周五核对封面","负责人尚未确定","发布时间待定","复核时间 09:45"],hold=["设计复核","美术组核对新封面","修改意见写入周报","样稿共有 12 页","下周二整理记录"],tra=["會議交接","週五核對封面","負責人尚未確定","發布時間待定","複核時間 09:45"];
    string Compact(IEnumerable<string> x)=>string.Concat(string.Concat(x).Where(c=>!char.IsWhiteSpace(c)));
    int Edit(string a,string b){int[] row=Enumerable.Range(0,b.Length+1).ToArray();for(int i=0;i<a.Length;i++){var next=new int[b.Length+1];next[0]=i+1;for(int j=0;j<b.Length;j++)next[j+1]=Math.Min(Math.Min(next[j]+1,row[j+1]+1),row[j]+(a[i]==b[j]?0:1));row=next;}return row[^1];}
    foreach(var (sample,reference) in new[]{("sim_card",sim),("sim_holdout",hold),("tra_card",tra),("sim_tiny",sim),("sim_rotated",sim)}){
        string text=await TesseractLocal.RealSyntheticCjkOnly(sample,default);
        var lines=text.Split('\n',StringSplitOptions.RemoveEmptyEntries|StringSplitOptions.TrimEntries);
        int matches=reference.Count(l=>lines.Contains(l,StringComparer.Ordinal)), errors=Edit(Compact(reference),Compact(lines));
        Console.WriteLine($"{sample}: {matches}/{reference.Length} exact lines present; {errors} edits vs {Compact(reference).Length} non-whitespace characters.");
        if(sample is "sim_card" or "sim_holdout")Check(lines.SequenceEqual(reference),"clean simplified office card differs");
        else if(sample=="tra_card")Check(matches>=4,"clean traditional card"); // Do not encode a missed title as required behaviour.
    }
}
zi.Dispose();Console.WriteLine($"{checks} checks passed; runtimeAvailable={realAvailable}.");
sealed class Synthetic:LocalOcr.IEngine{
    public string[] Languages=["eng"];public string? Last;public int Count;public bool Ready=true,Delay;public string Value="synthetic OCR";public byte[]? Seen;
    public readonly TaskCompletionSource Started=new(TaskCreationOptions.RunContinuationsAsynchronously);
    public bool Available(string language)=>Ready&&Languages.Contains(language,StringComparer.Ordinal);
    public async Task<string> ReadAsync(byte[] image,string language,CancellationToken ct){Seen=image;Last=language;Count++;if(Delay){Started.TrySetResult();await Task.Delay(Timeout.Infinite,ct);}return Value;}
}
