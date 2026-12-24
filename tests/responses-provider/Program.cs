using System.Net;
using System.Text;
using System.Text.Json;
const string placeholder="synthetic-sealed-placeholder";
int checks=0, sends=0;
void Check(bool value,string label){if(!value)throw new Exception(label);checks++;}
static HttpResponseMessage Json(string s,HttpStatusCode code=HttpStatusCode.OK,string mime="application/json")=>new(code){Content=new StringContent(s,Encoding.UTF8,mime)};
static string Envelope(string text="审阅这个合成草稿。")=>JsonSerializer.Serialize(new{@object="response",status="completed",output=new object[]{
    new{type="reasoning",summary=Array.Empty<object>()},
    new{type="message",role="assistant",status="completed",phase="final_answer",content=new[]{new{type="output_text",text=JsonSerializer.Serialize(new{kind="summary",text})}}}}});
async Task Reject(Func<Task> f,int status,string label){try{await f();throw new Exception(label+": accepted");}catch(AiAssistant.Problem e){Check(e.Status==status&&!e.Message.Contains(placeholder),label);}}
var off=new AiProviderSession(AiAssistant.Offline());using(off){
var initial=off.Status();Check(initial.Protocol==""&&initial.InferenceUrl==""&&initial.AudioUrl=="","offline empty wire state");
var reviews=new List<(string Url,string Type,string Body)>();
var handler=new Fake(async(q,ct)=>{
    ++sends;Check(q.Method==HttpMethod.Post&&q.Headers.Authorization?.Scheme=="Bearer"&&q.Headers.Authorization.Parameter==placeholder,"server-only fixture credential");
    if(q.Content is MultipartFormDataContent){reviews.Add((q.RequestUri!.AbsoluteUri,"multipart",""));return Json("{\"text\":\"合成转写\"}");}
    string body=await q.Content!.ReadAsStringAsync(ct);Check(!body.Contains(placeholder),"no token in request body");
    reviews.Add((q.RequestUri!.AbsoluteUri,q.Content.Headers.ContentType!.MediaType!,body));return Json(Envelope());});
const string address="https://MoCk.invalid:8443/gw/tenant/v2/";
const string baseUrl="https://mock.invalid:8443/gw/tenant/v2/";
foreach(var bad in new[]{"","Responses","other","chat"," responses"})await Reject(()=>Task.FromResult(off.Configure(1,address,"local-test","",placeholder,handler,bad)),400,"bad protocol");
foreach(var suffix in new[]{"responses","responses/","CHAT/COMPLETIONS/","audio/transcriptions"})await Reject(()=>Task.FromResult(off.Configure(1,address+suffix,"local-test","",placeholder,handler,"responses")),400,"no full operation roots");
foreach(var misleading in new[]{"responses","transcriptions"})
    await Reject(()=>Task.FromResult(off.Configure(1,address,"local-test","stt",misleading,handler,"responses")),400,"literal credential equal to a published protocol or fixed endpoint segment never appears in status");
Check(off.Status()==initial&&sends==0,"bad settings not applied and nothing sent");
var remote=off.Configure(1,address,"local-test","stt",placeholder,handler,"responses");
Check(remote.ConfigurationRevision==2&&remote.Destination=="mock.invalid:8443"&&remote.Protocol=="responses"&&remote.InferenceUrl==baseUrl+"responses"&&remote.AudioUrl==baseUrl+"audio/transcriptions"&&sends==0,"exact URLs + no probe or DNS");
Check(!JsonSerializer.Serialize(remote).Contains(placeholder),"no key in public status");
await Reject(()=>Task.FromResult(off.Begin(1,default)),409,"stale preview cannot send");
string task="summary",selected="  只传这段：😀\r\n合成。";
using(var lease=off.Begin(2,default)){
    var draft=await lease.Adapter.SuggestAsync(task,selected,lease.Token);
    Check(draft.Kind=="summary"&&draft.Text=="审阅这个合成草稿。"&&sends==1,"expected output, single send");
}
using(var d=JsonDocument.Parse(reviews[0].Body)){var a=d.RootElement;using var b=JsonDocument.Parse(a.GetProperty("input")[0].GetProperty("content")[0].GetProperty("text").GetString()!);
Check(reviews[0].Url==baseUrl+"responses"&&reviews[0].Type=="application/json"&&a.GetProperty("store").GetBoolean()==false&&b.RootElement.GetProperty("text").GetString()==selected,"reviewed UTF16 exact");}
const string reviewedPng="iVBORw0KGgoAAAANSUhEUgAAAAwAAAAJCAIAAACJ2loDAAAARklEQVR4nGM8K+DNgAoUX2xBE2FB5hh/2MrAwMDAwQgXeffjP7oiTKDcIMbAwMCEXxEE0FkRI2YQuGScQhPB4ru7Da/QRAAqxA1gYbkieAAAAABJRU5ErkJggg==";const string originalPng="iVBORw0KGgoAAAANSUhEUgAAAAwAAAAJCAIAAACJ2loDAAAAK0lEQVR4nGM8K+DNgAoUX2xBE2FiIAKwYAopN4iRY9JgVITFd3cbXqGJAACBuAX7PabG8QAAAABJRU5ErkJggg==";
using(var lease=off.Begin(2,default)){
    var draft=await lease.Adapter.VisionAsync(task,"image/png",reviewedPng,lease.Token);
    Check(draft.Kind=="summary"&&sends==2,"strict checked selected image only once");
}
using(var d=JsonDocument.Parse(reviews[1].Body)){var c=d.RootElement.GetProperty("input")[0].GetProperty("content");
Check(reviews[1].Url==baseUrl+"responses"&&c.GetArrayLength()==2&&c[0].GetProperty("text").GetString()==task&&c[1].GetProperty("image_url").GetString()=="data:image/png;base64,"+reviewedPng&&!reviews[1].Body.Contains(originalPng),"reviewed masked PNG exact, no filename/original");
}
using(var lease=off.Begin(2,default))await Reject(()=>lease.Adapter.VisionAsync(task,"image/png",Convert.ToBase64String(new byte[]{1}),lease.Token),400,"invalid image no further send");
Check(sends==2,"invalid media no send");
}
// Use fresh adapters below to keep one test independent of another.
byte[] Wav(){byte[] clip=new byte[48];"RIFF"u8.CopyTo(clip);clip[4]=40;"WAVEfmt "u8.CopyTo(clip.AsSpan(8));clip[16]=16;clip[20]=1;clip[22]=1;clip[24]=0x80;clip[25]=0x3e;clip[28]=0;clip[29]=0x7d;clip[32]=2;clip[34]=16;"data"u8.CopyTo(clip.AsSpan(36));clip[40]=4;return clip;}
int aCalls=0;
using(var a=AiAssistant.FromLocalSettings("https://relay.invalid/team/sub","img","speech",placeholder,new Fake(async(q,ct)=>{
    ++aCalls;Check(q.RequestUri!.AbsoluteUri=="https://relay.invalid/team/sub/audio/transcriptions"&&q.Content is MultipartFormDataContent,"audio stays sibling of Responses");
    var parts=((MultipartFormDataContent)q.Content!).ToDictionary(p=>p.Headers.ContentDisposition!.Name!.Trim('"'));Check((await parts["file"].ReadAsByteArrayAsync(ct)).SequenceEqual(Wav()),"same synthetic WAV");return Json("{\"text\":\"音符\"}");}),"responses")){
    Check(await a.TranscribeAsync("audio/wav",Convert.ToBase64String(Wav()),default)=="音符"&&aCalls==1,"single audio path");}
foreach(var (body, expected, code, mime) in new[]{
    (Envelope(),502,301,"application/json"),(Envelope(),502,401,"application/json"),(Envelope(),502,403,"application/json"),(Envelope(),502,404,"application/json"),(Envelope(),502,405,"application/json"),(Envelope(),429,429,"application/json"),(Envelope(),502,500,"application/json"),
    ("{}",502,200,"application/json"),("not JSON",502,200,"application/json"),("{\"choices\":[{\"message\":{\"content\":\"test\"}}]}",502,200,"application/json"),(Envelope(placeholder),502,200,"application/json"),(Envelope(),502,200,"text/event-stream"),(new string('x',98305),502,200,"application/json")}){
    int calls=0;using var a=AiAssistant.FromLocalSettings("https://relay.invalid","img","",placeholder,new Fake((q,ct)=>{calls++;Check(q.RequestUri!.AbsolutePath=="/v1/responses","no endpoint fallback");return Task.FromResult(Json(body,(HttpStatusCode)code,mime));}),"responses");
    await Reject(()=>a.SuggestAsync("summary","合成",default),expected,"fail closed "+code);Check(calls==1,"no retry "+code);}
foreach(var mode in new[]{"chat-completions","responses"}){using var a=AiAssistant.FromLocalSettings("https://r.invalid/v1","s","",placeholder,new Fake((q,t)=>throw new Exception("probe")),mode);
    Check(a.Protocol==mode&&a.AudioUrl==""&&a.InferenceUrl=="https://r.invalid/v1/"+(mode=="responses"?"responses":"chat/completions"),"mode preserved");}
var disconnected=new Fake((q,ct)=>throw new HttpRequestException("private fixture diagnostic"));using(var a=AiAssistant.FromLocalSettings("https://x.invalid","m","",placeholder,disconnected,"responses")){
    await Reject(()=>a.SuggestAsync("summary","合成",default),502,"transport failure remains generic");Check(disconnected.Count==1,"no transport retry in application");
}
var pendingHandler=new Fake(async(q,t)=>{await Task.Delay(Timeout.Infinite,t);return Json("{}");});
using(var session=new AiProviderSession(AiAssistant.Offline())){
    session.Configure(1,"https://r.invalid","m","",placeholder,pendingHandler);
    using(var op=session.Begin(2,default)){var pending=op.Adapter.SuggestAsync("summary","first",op.Token);
        Check(pendingHandler.Count==1,"one old chat call");var swapHandler=new Fake((_,_)=>throw new Exception("auto send"));
        var changed=session.Configure(2,"https://r.invalid","m","",placeholder,swapHandler,"responses");
        Check(changed.Protocol=="responses"&&changed.ConfigurationRevision==3&&swapHandler.Count==0&&op.Token.IsCancellationRequested,"same host same model protocol-only new revision");
        try{await pending;throw new Exception("expected cancellation");}catch(OperationCanceledException){Check(true,"in-flight cancelled");}
        await Reject(()=>Task.FromResult(session.Begin(2,default)),409,"old revision cannot route through new protocol");}
    var last=session.Disconnect(3);Check(last.Protocol==""&&last.InferenceUrl==""&&last.AudioUrl=="","disconnect clears routes");}
foreach(var (configured,pro,expected) in new[]{("remote",(string?)null,"chat-completions"),("remote","responses","responses"),("remote","invalid",""),("mock","responses","")}){
    foreach(var (k,v) in new[]{("MODE",configured),("PROTOCOL",pro),("BASE_URL","https://s.invalid"),("MODEL","fixture"),("API_KEY",placeholder)})Environment.SetEnvironmentVariable("SKYPILOT_AI_"+k,v);
    var noProbe=new Fake((_,_)=>throw new Exception("probe"));using var a=AiAssistant.FromEnvironment(noProbe);
    Check(a.Protocol==expected&&noProbe.Count==0&&Environment.GetEnvironmentVariable("SKYPILOT_AI_API_KEY")==null,"environment protocol validated offline");}
Console.WriteLine($"{checks} integrated Responses adapter assertions passed; in-process fake service only; no external requests, real keys or data.");
sealed class Fake(Func<HttpRequestMessage,CancellationToken,Task<HttpResponseMessage>> handler):HttpMessageHandler{
    internal int Count;protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request,CancellationToken ct){Count++;return handler(request,ct);}
}
