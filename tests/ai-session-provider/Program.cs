using System.Net;
using System.Text.Json;

int passed=0;
void Check(bool condition,string name){if(!condition)throw new Exception(name);passed++;}
void Fail(Action act,int status,string name){try{act();}catch(AiAssistant.Problem p){Check(p.Status==status,name);return;}throw new Exception(name);}
const string fixture="synthetic-placeholder-value-not-a-credential";
const string address="https://demo.invalid:8443/custom-prefix";
var session=new AiProviderSession(AiAssistant.Offline());
var original=session.Status();
Check(!original.Configured && original.ConfigurationRevision==1 && original.Destination=="","offline startup");
using(var legacy=session.Begin(null,default)){Check(!legacy.Adapter.Configured,"untouched startup legacy read");}
Fail(()=>session.Begin(-1,default),409,"malformed legacy header denied");
Fail(()=>session.Disconnect(null),409,"settings always require reviewed revision");
foreach(var bad in new []{"http://demo.invalid","https://127.0.0.1","https://localhost/path","https://u@a.invalid","https://example.invalid?x","https://example.invalid#x"," relative ","https://api.localhost/test","https://api.localhost./test","https://example.invalid/v1/chat/completions/","https://example.invalid/v1/audio/transcriptions","https://example.invalid/v1/has%20space","https://example.invalid/a//b","https://example.invalid/private/"+fixture,"https://example.invalid/sk-xxxxxxxxxx"})
    Fail(()=>session.Configure(1,bad,"synthetic","",fixture),400,"invalid endpoints");
foreach(var bad in new[]{"","../name","sk-synthetic","contains spaces",new string('x',161),"/start"})
    Fail(()=>session.Configure(1,address,bad,"",fixture),400,"invalid models");
foreach(var field in new[]{"x y",new string('x',2049),"", "\nnope"})
    Fail(()=>session.Configure(1,address,"synthetic","",field),400,"invalid keys");
Fail(()=>session.Configure(1,address,"model","bad audio",fixture),400,"invalid audio");
Fail(()=>session.Configure(1,address,"prefix"+fixture,"",fixture),400,"cannot expose key in model");
Fail(()=>session.Configure(1,address,"model","prefix"+fixture,fixture),400,"cannot expose key in speech model");
Fail(()=>session.Configure(1,"https://"+fixture+".invalid","model","",fixture),400,"cannot expose key in public destination");
Check(session.Status()==original,"no rejected config mutates session");
var fake=new SlowHandler();
var chosen=session.Configure(1,address,"synthetic-text","synthetic-audio",fixture,fake);
Check(chosen.ConfigurationRevision==2 && chosen.Model=="synthetic-text" && chosen.Destination=="demo.invalid:8443" && chosen.AudioSupported && chosen.Configured,"complete nonsecret chosen snapshot");
Check(session.Status()==chosen && fake.Sends==0 && !JsonSerializer.Serialize(chosen).Contains(fixture),"configure/status send nothing, do not echo secret");
Fail(()=>session.Begin(1,default),409,"preconfigure preview stale");
Fail(()=>session.Begin(null,default),409,"changed config requires revision even from legacy clients");
Fail(()=>session.Configure(1,address,"model","",fixture),409,"stale configure");
Fail(()=>session.Disconnect(1),409,"stale disconnect");
using(var op=session.Begin(2,default)){
    Fail(()=>session.Begin(2,default),429,"single flight");
    var pending=op.Adapter.SuggestAsync("summary","synthetic draft",op.Token);
    await fake.Entered.Task.WaitAsync(TimeSpan.FromSeconds(2));
    var newWire=new CountingHandler();
    var newChoice=session.Configure(2,"https://other.invalid", "new-text","",fixture,newWire);
    Check(newChoice.ConfigurationRevision==3 && !newChoice.AudioSupported && newChoice.Destination=="other.invalid","replacement snapshot");
    Check(fake.Sends==1 && newWire.Sends==0 && op.Adapter.Destination=="demo.invalid:8443","request pinned, never moves to replacement");
    Check(fake.Cancelled && op.Token.IsCancellationRequested && !fake.Disposed,"old transport cancelled but alive for lease");
    Fail(()=>session.Begin(3,default),429,"busy until old operation exits");
    try{await pending;throw new Exception("request not cancelled");}catch(OperationCanceledException){Check(true,"old pending cancelled");}
    op.Dispose(); op.Dispose();
    Check(fake.Disposed && !newWire.Disposed,"only old transport disposed after last lease");
    using(var now=session.Begin(3,default)){Check(now.Adapter.Model=="new-text","subsequent explicit generation uses new adapter");}
    var offline=session.Disconnect(3);
    Check(offline.ConfigurationRevision==4 && !offline.Configured && newWire.Disposed && newWire.Sends==0 && !offline.AudioSupported,"disconnect cancels/clears without network");
}
Fail(()=>session.Begin(3,default),409,"old preview after disconnect");
Fail(()=>session.Begin(null,default),409,"disconnect cannot restore startup compatibility");
using(var offline=session.Begin(4,default)){Check(!offline.Adapter.Configured,"explicit generation is offline");}
var first=session.Status().ConfigurationRevision;var winners=0;var refused=0;
await Task.WhenAll(Enumerable.Range(0,48).Select(_=>Task.Run(()=>{
    try{session.Configure(first,address,"concurrent-model","",fixture,new CountingHandler());Interlocked.Increment(ref winners);}
    catch(AiAssistant.Problem p) when(p.Status==409){Interlocked.Increment(ref refused);}
})));
Check(winners==1 && refused==47 && session.Status().ConfigurationRevision==first+1,"only one stale-tab concurrent configuration wins");
session.Dispose();session.Dispose();
try{session.Status();throw new Exception("closed session visible");}catch(ObjectDisposedException){Check(true,"session disposed");}
Console.WriteLine($"{passed} session-provider checks passed; no network sockets or provider requests.");
sealed class SlowHandler:HttpMessageHandler{
    internal TaskCompletionSource Entered {get;}=new(TaskCreationOptions.RunContinuationsAsynchronously);
    internal int Sends; internal bool Cancelled,Disposed;
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage r,CancellationToken ct){
        Interlocked.Increment(ref Sends);
        if(r.RequestUri!.ToString()!="https://demo.invalid:8443/custom-prefix/chat/completions"||r.Headers.Authorization?.Scheme!="Bearer")throw new Exception("wrong outgoing fixture");
        using var registration=ct.Register(()=>Cancelled=true);
        Entered.TrySetResult();await Task.Delay(Timeout.Infinite,ct);
        return new HttpResponseMessage(HttpStatusCode.BadGateway);
    }
    protected override void Dispose(bool value){Disposed=true;base.Dispose(value);}
}
sealed class CountingHandler:HttpMessageHandler{
    internal int Sends;internal bool Disposed;
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage r,CancellationToken ct){Interlocked.Increment(ref Sends);throw new Exception("unexpected outbound call");}
    protected override void Dispose(bool value){Disposed=true;base.Dispose(value);}
}
