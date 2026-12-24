using System.Net;
using System.Text;
using System.Text.Json;
int checks=0;
void Ok(bool yes, string desc) { if(!yes) throw new Exception(desc); checks++; }
void E(string k,string? v)=> Environment.SetEnvironmentVariable("SKYPILOT_AI_"+k,v);
const string fake="contract-test-not-a-real-secret";
void Config(string? mode="remote",string address="https://synthetic.invalid/test-v1"){
    E("MODE",mode);E("BASE_URL",address);E("MODEL","deepseek-test");E("API_KEY",fake);
}
static string Envelope(string draft,string finish="stop") => JsonSerializer.Serialize(new { choices=new[] { new { message = new { role="assistant",content=draft }, finish_reason=finish } } });
static HttpResponseMessage Reply(string body,HttpStatusCode status=HttpStatusCode.OK, string mime="application/json") => new(status) {Content=new StringContent(body,Encoding.UTF8,mime)};
async Task<int> Err(Func<Task> act){try{await act();return -1;}catch(AiAssistant.Problem e){Ok(!e.Message.Contains(fake),"leak error");return e.Status;}}
Config(null);using(var app=AiAssistant.FromEnvironment()){Ok(!app.Configured&&app.Provider=="none"&&app.Model==""&&app.Destination=="","default");Ok(await Err(()=>app.SuggestAsync("test","hello",default))==503,"offline");}
Config("mock");using(var ai=AiAssistant.FromEnvironment()){
    Ok(ai.Model=="local-mock"&&ai.Provider=="mock"&&ai.Destination=="","mock");
    foreach(var k in new[]{"summary","rewrite","checklist","dedupe"}){var s=await ai.SuggestAsync(k,"  甲\r\n  甲\r\n乙",default);Ok(s.Kind==k&&s.Text.Length>0,"example mode");}
    var v=await ai.SuggestAsync("请把以下内容去重","x\nx\ny",default);Ok(v.Kind=="dedupe"&&v.Text=="x\ny","natural mode");
    foreach(var t in new[]{"",new string('x',241),"\0"})Ok(await Err(()=>ai.SuggestAsync(t,"body",default))==400,"bad task");
    foreach(var t in new[]{" ",new string('x',8001),"\u0001"})Ok(await Err(()=>ai.SuggestAsync("t",t,default))==400,"bad text");
    var legal=await ai.SuggestAsync(new string('t',240),new string('s',8000),default);Ok(legal.Text.Length==8000,"inclusive limits");
}
foreach(var u in new[]{"http://synthetic.invalid","https://user:password@synthetic.invalid/v1","https://synthetic.invalid/path?key=q","https://synthetic.invalid/#x","https://127.0.0.1/v1"," relative"}){Config("remote",u);using var a=AiAssistant.FromEnvironment();Ok(!a.Configured,"unsafe address");}
Config();int sends=0;
var fakeWire=new Handler(async (q,token)=>{
    sends++;Ok(q.Method==HttpMethod.Post&&q.RequestUri!.AbsoluteUri=="https://synthetic.invalid/test-v1/chat/completions","target");
    Ok(q.Headers.Authorization?.Parameter==fake,"header");
    var req=JsonDocument.Parse(await q.Content!.ReadAsStringAsync(token)).RootElement;
    Ok(req.GetProperty("model").GetString()=="deepseek-test"&&!req.GetProperty("stream").GetBoolean()&&!req.TryGetProperty("tools",out _),"wire");
    var input=JsonDocument.Parse(req.GetProperty("messages")[1].GetProperty("content").GetString()!).RootElement;
    Ok(input.EnumerateObject().Count()==2 && input.GetProperty("text").GetString()=="only this synthetic note"&&input.GetProperty("task").GetString()=="summary","explicit text only");
    return Reply(Envelope("""{"kind":"summary","text":"synthetic draft"}"""));
});
using(var ai=AiAssistant.FromEnvironment(fakeWire)){Ok(Environment.GetEnvironmentVariable("SKYPILOT_AI_API_KEY")==null,"erased inherited key");Ok(ai.Configured&&ai.Provider=="remote"&&ai.Destination=="synthetic.invalid","configured");
    var s=await ai.SuggestAsync("summary","only this synthetic note",default);Ok(s.Kind=="summary"&&s.Text=="synthetic draft"&&sends==1,"roundtrip");}
Config("remote","https://synthetic.invalid:444");using(var a=AiAssistant.FromEnvironment(new Handler((q,t)=>{Ok(q.RequestUri!.AbsolutePath=="/v1/chat/completions","implicit version");return Task.FromResult(Reply("{}",HttpStatusCode.BadGateway));}))){Ok(a.Destination=="synthetic.invalid:444","nonstandard port");Ok(await Err(()=>a.SuggestAsync("summary","body",default))==502,"bad gateway");}
foreach(var (reply, code) in new[]{
    (Reply(Envelope("""{"kind":"summary","text":"one","actions":[1]}""")),502),(Reply(Envelope("""{"kind":"summary","kind":"dedupe","text":"x"}""")),502),
    (Reply(Envelope("""{"kind":"rewrite","text":"x"}""")),502),(Reply(Envelope("""{"kind":"summary","text":" "}""")),502),
    (Reply(Envelope("""{"kind":"summary","text":"x"}""","length")),502),(Reply(Envelope(JsonSerializer.Serialize(new {kind="summary",text=fake}))),502),
    (Reply("{}",HttpStatusCode.Found),502),(Reply("{}",HttpStatusCode.Unauthorized),502),(Reply("{}",HttpStatusCode.TooManyRequests),429),
    (Reply("<html>",mime:"text/html"),502),(Reply(new string('a',100000)),502),(Reply("{"),502)}){
    Config();using var ai=AiAssistant.FromEnvironment(new Handler((q,t)=>Task.FromResult(reply)));
    Ok(await Err(()=>ai.SuggestAsync("summary","body",default))==code,"unexpected wire input");
}
Config();var entered=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
using(var ai=AiAssistant.FromEnvironment(new Handler(async(q,t)=>{entered.SetResult();await Task.Delay(Timeout.Infinite,t);return Reply("{}");}))){
    using var op=ai.Begin(default);var pending=ai.SuggestAsync("t","text",op.Token); await entered.Task;
    try{using var b=ai.Begin(default);throw new Exception("busy missing");}catch(AiAssistant.Problem e){Ok(e.Status==429,"busy");}
    ai.Stop();try{await pending;throw new Exception("stop did not cancel");}catch(OperationCanceledException){Ok(op.Token.IsCancellationRequested,"stop cancels wire");}
}
Console.WriteLine(checks+" synthetic contract assertions passed; remote transport replaced with in-process handler (0 provider calls).");
sealed class Handler(Func<HttpRequestMessage,CancellationToken,Task<HttpResponseMessage>> fn):HttpMessageHandler{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage q,CancellationToken ct)=>fn(q,ct);
}
