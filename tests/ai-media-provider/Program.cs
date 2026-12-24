using System.Buffers.Binary;
using System.IO.Compression;
using System.Net;
using System.Text;
using System.Text.Json;

int checks=0,calls=0;
void Check(bool ok,string desc){if(!ok)throw new Exception(desc);checks++;}
const string demoKey="not-a-real-auth-secret-xyz987";
static void Env(string? mode,string? audio=null,string? address="https://synthetic.invalid/test/prefix")
{
    foreach(var (k,v) in new[]{("MODE",mode),("API_KEY",demoKey),("MODEL","vision-synthetic"),("AUDIO_MODEL",audio),("BASE_URL",address)})
        Environment.SetEnvironmentVariable("SKYPILOT_AI_"+k,v);
}
async Task Reject(Func<Task> action,int code,string what){
    try{await action();throw new Exception(what+": unexpected success");}
    catch(AiAssistant.Problem e){Check(e.Status==code&&!e.Message.Contains(demoKey),what);}
}
static string B(byte[] b)=>Convert.ToBase64String(b);
static uint Crc(ReadOnlySpan<byte> data){uint c=uint.MaxValue;foreach(byte v in data){c^=v;for(int i=0;i<8;i++)c=(c>>1)^((c&1)==1?0xedb88320u:0);}return ~c;}
static byte[] Chunk(string type,byte[] data){
    var c=new byte[12+data.Length];BinaryPrimitives.WriteInt32BigEndian(c,data.Length);
    Encoding.ASCII.GetBytes(type).CopyTo(c,4);data.CopyTo(c,8);BinaryPrimitives.WriteUInt32BigEndian(c.AsSpan(c.Length-4),Crc(c.AsSpan(4,c.Length-8)));return c;
}
static byte[] Png(int w=2,int h=3,string? extra=null,byte? rowFilter=null,byte[]? supplied=null){
    var hdr=new byte[13];BinaryPrimitives.WriteInt32BigEndian(hdr,w);BinaryPrimitives.WriteInt32BigEndian(hdr.AsSpan(4),h);hdr[8]=8;hdr[9]=6;
    byte[] pixels=new byte[w is >0 and <5000 && h is >0 and <5000 && (long)w*h<=1000 ? (w*4+1)*h : 9];if(rowFilter!=null)pixels[0]=rowFilter.Value;
    using var compressed=new MemoryStream(); using(var z=new ZLibStream(compressed,CompressionLevel.SmallestSize,true)){z.Write(pixels);}
    return ((byte[])[137,80,78,71,13,10,26,10]).Concat(Chunk("IHDR",hdr)).Concat(extra==null?[]:Chunk(extra,[1,2,3]))
        .Concat(Chunk("IDAT",supplied??compressed.ToArray())).Concat(Chunk("IEND",[])).ToArray();
}
static byte[] Wav(int rate=16000,int frames=8,int channels=1){
    var data=new byte[44+frames*channels*2];"RIFF"u8.CopyTo(data); BinaryPrimitives.WriteInt32LittleEndian(data.AsSpan(4),data.Length-8);
    "WAVEfmt "u8.CopyTo(data.AsSpan(8));BinaryPrimitives.WriteInt32LittleEndian(data.AsSpan(16),16); data[20]=1;
    data[22]=(byte)channels;BinaryPrimitives.WriteInt32LittleEndian(data.AsSpan(24),rate);
    BinaryPrimitives.WriteInt32LittleEndian(data.AsSpan(28),rate*channels*2);data[32]=(byte)(channels*2);data[34]=16;
    "data"u8.CopyTo(data.AsSpan(36));BinaryPrimitives.WriteInt32LittleEndian(data.AsSpan(40),data.Length-44); return data;
}
static byte[] Changed(byte[] source,int at,byte value){var bytes=(byte[])source.Clone();bytes[at]=value;return bytes;}
static HttpResponseMessage Json(object value,HttpStatusCode code=HttpStatusCode.OK)=>new(code){Content=new StringContent(JsonSerializer.Serialize(value),Encoding.UTF8,"application/json")};
var png=Png();var wav=Wav();var jpg=Convert.FromBase64String("/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjL/wAARCAADAAIDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUFBAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVWV1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAECAxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVmZ2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq8vP09fb3+Pn6/9oADAMBAAIRAxEAPwDiaKKKg+iP/9k=");
Env(null);using(var a=AiAssistant.FromEnvironment()){Check(!a.VisionSupported&&!a.AudioSupported&&a.AudioModel=="","none");await Reject(()=>a.VisionAsync("summary","image/png",B(png),default),503,"vision unavailable");await Reject(()=>a.TranscribeAsync("audio/wav",B(wav),default),503,"audio unavailable");}
Env("mock");using(var a=AiAssistant.FromEnvironment()){
    Check(a.VisionSupported&&a.AudioSupported&&a.AudioModel=="local-mock-audio","mock flags");
    foreach(var (mime,bytes) in new[]{("image/png",png),("image/jpeg",jpg)})foreach(var kind in new[]{"summary","rewrite","checklist","dedupe"}){
        var v=await a.VisionAsync(kind,mime,B(bytes),default);Check(v.Kind==kind&&v.Text.Contains("模拟")&&v.Text.Contains("2×3"),"honest mock "+mime);
    }
    // Exact MIME bytes from a 9×13 synthetic canvas (Chromium 140.0.7339.16).
    Check((await a.VisionAsync("summary","image/png","iVBORw0KGgoAAAANSUhEUgAAAAkAAAANCAYAAAB7AEQGAAAAMklEQVR4AcyPQQoAAAQEl8fyJj7LWVEuytbepp2WscgVJBZoeqUbnladK6FphVZLP6AEAAD//2ZXto0AAAAGSURBVAMA4GsSG9YOt6gAAAAASUVORK5CYII=",default)).Text.Contains("9×13"),"Chromium canvas png");
    Check((await a.VisionAsync("summary","image/jpeg","/9j/4AAQSkZJRgABAQAAAQABAAD/4gHYSUNDX1BST0ZJTEUAAQEAAAHIAAAAAAQwAABtbnRyUkdCIFhZWiAH4AABAAEAAAAAAABhY3NwAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAQAA9tYAAQAAAADTLQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAlkZXNjAAAA8AAAACRyWFlaAAABFAAAABRnWFlaAAABKAAAABRiWFlaAAABPAAAABR3dHB0AAABUAAAABRyVFJDAAABZAAAAChnVFJDAAABZAAAAChiVFJDAAABZAAAAChjcHJ0AAABjAAAADxtbHVjAAAAAAAAAAEAAAAMZW5VUwAAAAgAAAAcAHMAUgBHAEJYWVogAAAAAAAAb6IAADj1AAADkFhZWiAAAAAAAABimQAAt4UAABjaWFlaIAAAAAAAACSgAAAPhAAAts9YWVogAAAAAAAA9tYAAQAAAADTLXBhcmEAAAAAAAQAAAACZmYAAPKnAAANWQAAE9AAAApbAAAAAAAAAABtbHVjAAAAAAAAAAEAAAAMZW5VUwAAACAAAAAcAEcAbwBvAGcAbABlACAASQBuAGMALgAgADIAMAAxADb/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/2wBDAQMDAwQDBAgEBAgQCwkLEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBD/wAARCAANAAkDASIAAhEBAxEB/8QAFwAAAwEAAAAAAAAAAAAAAAAAAAYHCf/EACUQAAEDAgMJAAAAAAAAAAAAAAIBAwYABAcSIQURFBUXMVel0v/EABQBAQAAAAAAAAAAAAAAAAAAAAX/xAAbEQACAgMBAAAAAAAAAAAAAAABAgMEAAURQf/aAAwDAQACEQMRAD8Azqw/iEAkGxnryVSjlt2F0TQNcawzmbQAVCymKquqkm/tpTN0zwa8ge1tfiozRS8GyrxRhGrqxHp704DZ1FqeVpEtuoPg5wZ//9k=",default)).Text.Contains("9×13"),"Chromium canvas jpeg");
    foreach(var invalid in new[]{"","https://synthetic.invalid/a.png","data:image/png;base64,"+B(png),B(png)+"    ",B(png)+"\n","Xb=="})
        await Reject(()=>a.VisionAsync("summary","image/png",invalid,default),400,"noncanonical/base64 only");
    foreach(var invalid in new[]{Png(0,2),Png(4097,1),Png(4000,3000),Png(extra:"tEXt"),Png(extra:"acTL"),Png(rowFilter:8),Png(supplied:[1,2]),png[..^2],Changed(png,20,(byte)(png[20]^1)),png.Concat((byte[])[0]).ToArray(),jpg})
        await Reject(()=>a.VisionAsync("summary","image/png",B(invalid),default),400,"invalid png");
    foreach(var invalid in new[]{jpg[..^1],jpg.Concat((byte[])[0]).ToArray(),png})
        await Reject(()=>a.VisionAsync("summary","image/jpeg",B(invalid),default),400,"invalid jpeg");
    await Reject(()=>a.VisionAsync("x","image/svg+xml",B(png),default),400,"no SVG");
    await Reject(()=>a.VisionAsync(new string('x',241),"image/png",B(png),default),400,"long image task");
    await Reject(()=>a.VisionAsync("summary","image/png",B(new byte[AiMedia.BytesLimit+1]),default),413,"1 MiB+1 same encoded length");
    foreach(var good in new[]{wav,Wav(8000,160000,2),Wav(48000,12,2)}){
        var v=await a.TranscribeAsync("audio/wav",B(good),default);Check(v.Contains("模拟")&&v.Contains("未进行语音识别"),"valid duration/sampling");
    }
    foreach(var bad in new[]{Wav(16000,0),Wav(8000,160001),Wav(7999),Wav(48001),Wav(16000,1,3),Changed(wav,20,3),Changed(wav,24,5),Changed(wav,34,8),Changed(wav,40,0),wav.Concat((byte[])[4]).ToArray(),png})
        await Reject(()=>a.TranscribeAsync("audio/wav",B(bad),default),400,"invalid audio");
    await Reject(()=>a.TranscribeAsync("audio/webm",B(wav),default),400,"no unverifiable WebM");
}
foreach(var invalid in new[]{null,"","../../engine","sk-secret",demoKey}){
    Env("remote",invalid);using var a=AiAssistant.FromEnvironment(new Handler((_,_)=>throw new Exception("unapproved send")));
    Check(a.VisionSupported&&!a.AudioSupported&&a.AudioModel=="","invalid audio model disabled");await Reject(()=>a.TranscribeAsync("audio/wav",B(wav),default),503,"no audio send");
}
Env("remote","speech-test");
using(var a=AiAssistant.FromEnvironment(new Handler(async(req,ct)=>{
    calls++;Check(req.Method==HttpMethod.Post&&req.Headers.Authorization?.Parameter==demoKey,"auth");Check(req.RequestUri!.Host=="synthetic.invalid","same destination");
    if(req.Content is MultipartFormDataContent form){
        Check(req.RequestUri.AbsolutePath=="/test/prefix/audio/transcriptions","audio route");
        var fields=form.ToDictionary(f=>f.Headers.ContentDisposition!.Name!.Trim('"'));Check(fields.Count==3,"only file/model/format");
        Check(await fields["model"].ReadAsStringAsync(ct)=="speech-test"&&await fields["response_format"].ReadAsStringAsync(ct)=="json","explicit separate model");
        Check(fields["file"].Headers.ContentType!.MediaType=="audio/wav"&&fields["file"].Headers.ContentDisposition!.FileName!.Trim('"')=="clip.wav"&&(await fields["file"].ReadAsByteArrayAsync(ct)).SequenceEqual(wav),"exact synthetic reviewed bytes; no original name");
        return Json(new{text="合成转写",usage=new{seconds=1}});
    }
    Check(req.RequestUri.AbsolutePath=="/test/prefix/chat/completions","vision route");
    using var doc=JsonDocument.Parse(await req.Content!.ReadAsStringAsync(ct));var root=doc.RootElement;var items=root.GetProperty("messages")[1].GetProperty("content");
    Check(!root.TryGetProperty("tools",out _)&&root.GetProperty("model").GetString()=="vision-synthetic"&&!root.GetProperty("stream").GetBoolean(),"no tools/stream");Check(items.GetArrayLength()==2&&items[0].GetProperty("text").GetString()=="summary"&&items[1].GetProperty("image_url").GetProperty("url").GetString()=="data:image/png;base64,"+B(png),"exact reviewed image+task");
    return Json(new{choices=new[]{new{message=new{content="""{"kind":"summary","text":"合成图稿"}"""},finish_reason="stop"}}});
}))){
    Check(a.AudioModel=="speech-test"&&a.AudioSupported&&a.VisionSupported&&a.Destination=="synthetic.invalid","flags");
    Check((await a.VisionAsync("summary","image/png",B(png),default)).Text=="合成图稿","vision reply");
    Check(await a.TranscribeAsync("audio/wav",B(wav),default)=="合成转写","audio reply");Check(calls==2,"one send per request");
}
foreach(var (response,code) in new[]{
    (Json(new{text=demoKey}),502),(Json(new{text="",usage=99}),502),(Json(new{text="hello",command="run"}),502),(Json(new{actions=new[]{"x"}}),502),
    (Json(new{text=new string('x',8001)}),502),(Json(new{text=new string('x',110000)}),502),(Json(new{text="bad"},HttpStatusCode.Found),502),
    (Json(new{error=demoKey},HttpStatusCode.Unauthorized),502),(Json(new{error=demoKey},HttpStatusCode.TooManyRequests),429)}){
    Env("remote","speech-test");using var a=AiAssistant.FromEnvironment(new Handler((_,_)=>Task.FromResult(response)));
    await Reject(()=>a.TranscribeAsync("audio/wav",B(wav),default),code,"invalid upstream/codes");
}
Env("remote","speech-test");var started=new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
using(var a=AiAssistant.FromEnvironment(new Handler(async(_,ct)=>{started.SetResult();await Task.Delay(Timeout.Infinite,ct);return Json(new{text="unexpected"});}))){
    using var op=a.Begin(default);var pending=a.TranscribeAsync("audio/wav",B(wav),op.Token);await started.Task;
    try{using var dup=a.Begin(default);throw new Exception("not busy");}catch(AiAssistant.Problem e){Check(e.Status==429,"shared gate across text/vision/voice");}
    a.Stop();try{await pending;throw new Exception("not cancelled");}catch(OperationCanceledException){Check(op.Token.IsCancellationRequested,"cancelled");}
}
Console.WriteLine($"{checks} synthetic multimodal assertions passed; PNG/JPEG/WAV validation, mock disclosure, isolated transport, cancellation (0 external calls).");
sealed class Handler(Func<HttpRequestMessage,CancellationToken,Task<HttpResponseMessage>> fn):HttpMessageHandler{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage req,CancellationToken ct)=>fn(req,ct);
}
