using System.Globalization;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using Microsoft.AspNetCore.Hosting.Server;
using Microsoft.AspNetCore.Hosting.Server.Features;
using SkyPilot.Daily.Office;
using SkyPilot.Daily.Browser;
using SkyPilot.Daily.Desktop;

const int JsonLimit=8192;
const string Xlsx="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
if(args is ["--help"]){
    Console.WriteLine("SkyPilot Linux Desk · 使用随附启动脚本，或直接启动本程序以显示本机地址。默认离线；显式配置远程 AI 后，仅在确认后提交指定文字、单张图片或一段短录音。");
    return 0;
}
if(args.Length!=0){Console.Error.WriteLine("不支持此参数。可用 --help。");return 2;}
if(!OperatingSystem.IsLinux()){Console.Error.WriteLine("这是 Linux 版。");return 2;}
var htmlRoot=Path.Combine(AppContext.BaseDirectory,"web");
var files=new Dictionary<string,(byte[] Value,string Mime)>(StringComparer.Ordinal);
try{
    files["/"]= (File.ReadAllBytes(Path.Combine(htmlRoot,"index.html")),"text/html; charset=utf-8");
    files["/styles.css"]= (File.ReadAllBytes(Path.Combine(htmlRoot,"styles.css")),"text/css; charset=utf-8");
    files["/app.js"]= (File.ReadAllBytes(Path.Combine(htmlRoot,"app.js")),"text/javascript; charset=utf-8");
    files["/window-preview.js"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"window-preview.js")),"text/javascript; charset=utf-8");
    files["/preview-mount.js"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"preview-mount.js")),"text/javascript; charset=utf-8");
    files["/folder-workbooks.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"folder-workbooks.mjs")),"text/javascript; charset=utf-8");
    files["/stock-compare.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"stock-compare.mjs")),"text/javascript; charset=utf-8");
    files["/local-receipts.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"local-receipts.mjs")),"text/javascript; charset=utf-8");
    files["/local-files.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"local-files.mjs")),"text/javascript; charset=utf-8");
    files["/desktop-launch.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"desktop-launch.mjs")),"text/javascript; charset=utf-8");
    files["/desktop-nav.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"desktop-nav.mjs")),"text/javascript; charset=utf-8");
    files["/local-text.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"local-text.mjs")),"text/javascript; charset=utf-8");
    files["/local-text.css"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"local-text.css")),"text/css; charset=utf-8");
    files["/ai-assistant.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"ai-assistant.mjs")),"text/javascript; charset=utf-8");
    files["/ai-assistant.css"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"ai-assistant.css")),"text/css; charset=utf-8");
    files["/task-palette.mjs"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"task-palette.mjs")),"text/javascript; charset=utf-8");
    files["/task-palette.css"]=(File.ReadAllBytes(Path.Combine(htmlRoot,"task-palette.css")),"text/css; charset=utf-8");
    foreach(var name in new[]{"core-hub.css","local-file-label.mjs","core-checklist.mjs","core-checklist-state.mjs","quote-locator.mjs","vision-mask.mjs","core-document.mjs","core-vision.mjs","core-voice.mjs","core-guided.mjs","provider-route.mjs","core-settings.mjs","core-speak.mjs","core-native-draft.mjs"})
        files["/"+name]=(File.ReadAllBytes(Path.Combine(htmlRoot,name)),name.EndsWith(".css",StringComparison.Ordinal)?"text/css; charset=utf-8":"text/javascript; charset=utf-8");
    if(files.Values.Any(x=>x.Value.Length is <1 or >1_000_000))throw new InvalidDataException();
}catch(Exception e) when(e is IOException or InvalidDataException or UnauthorizedAccessException){
    Console.Error.WriteLine("启动失败：缺少随包网页文件，请完整解压。");return 2;
}

string session=Convert.ToHexString(RandomNumberGenerator.GetBytes(24));
var text=Encoding.UTF8.GetString(files["/"].Value);
if(!text.Contains("__SKYPILOT_SESSION__",StringComparison.Ordinal)){Console.Error.WriteLine("启动失败：本机页面未包含会话边界。");return 2;}
files["/"]=(Encoding.UTF8.GetBytes(text.Replace("__SKYPILOT_SESSION__",session,StringComparison.Ordinal)),files["/"].Mime);

using var ai=new AiProviderSession(AiAssistant.FromEnvironment());
using var state=new DailyState();
using var comparison=new CompareSessions();
using var browser=new BrowserSessions();
using var nativeDraft=new NativeDraftHandoff();
using var localOcr=new LocalOcr();
using var localDocx=new LocalDocx();
var browserSync=new object();
var office=new InventoryWorkbook(state.Root);
using var onlyOne=new SemaphoreSlim(1,1);
var builder=WebApplication.CreateSlimBuilder(new WebApplicationOptions{
    Args=[], ApplicationName=typeof(Program).Assembly.GetName().Name,
    ContentRootPath=AppContext.BaseDirectory, EnvironmentName="Production"
});
builder.Configuration.Sources.Clear();
builder.Logging.ClearProviders();
builder.WebHost.ConfigureKestrel(o=>{
    o.AddServerHeader=false;
    o.Listen(IPAddress.Loopback,0);
    o.Limits.MaxRequestBodySize=InventoryWorkbook.MaxUploadBytes;
    o.Limits.MaxRequestHeadersTotalSize=8192;
    o.Limits.RequestHeadersTimeout=TimeSpan.FromSeconds(5);
    o.Limits.KeepAliveTimeout=TimeSpan.FromSeconds(20);
    o.Limits.MaxConcurrentConnections=24;
});
var app=builder.Build();
app.Lifetime.ApplicationStopping.Register(()=>{lock(browserSync){state.Stop();browser.Stop();comparison.Stop();ai.Stop();nativeDraft.Stop();localOcr.Stop();localDocx.Stop();}});

IResult Error(string message,int code=400)=>Results.Json(new{ok=false,error=message},statusCode:code);
string Authority(HttpContext c)=>"127.0.0.1:"+c.Connection.LocalPort.ToString(CultureInfo.InvariantCulture);
bool ValidSession(string? got)=>got?.Length==session.Length&&CryptographicOperations.FixedTimeEquals(
    Encoding.UTF8.GetBytes(session),Encoding.UTF8.GetBytes(got));

app.Use(async (c,next)=>{
    c.Response.Headers.CacheControl="no-store";
    c.Response.Headers["X-Content-Type-Options"]="nosniff";
    c.Response.Headers["X-Frame-Options"]="DENY";
    c.Response.Headers["Referrer-Policy"]="no-referrer";
    c.Response.Headers["Permissions-Policy"]=c.Request.Path=="/"?"camera=(), microphone=(self), geolocation=(), display-capture=(self), on-device-speech-recognition=(self)":"camera=(), microphone=(), geolocation=(), display-capture=(), on-device-speech-recognition=()";
    c.Response.Headers["Content-Security-Policy"]="default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'";
    if(!IPAddress.Loopback.Equals(c.Connection.RemoteIpAddress)
       ||c.Request.Host.Value!=Authority(c)){
        await Error("只接受本机回环地址。",403).ExecuteAsync(c);return;
    }
    if(c.Request.Path.StartsWithSegments("/api")){
        if(!HttpMethods.IsPost(c.Request.Method)||c.Request.QueryString.HasValue||
           c.Request.Headers.Origin.Count!=1||c.Request.Headers.Origin[0]!="http://"+Authority(c)||
           c.Request.Headers["X-SkyPilot-Session"].Count!=1||!ValidSession(c.Request.Headers["X-SkyPilot-Session"][0])||
           (c.Request.Headers.TryGetValue("Sec-Fetch-Site",out var where)&&(where.Count!=1||where[0]!="same-origin"))){
            await Error("请求不属于当前本机助手页面。",403).ExecuteAsync(c);return;
        }
    }
    try{await next();}
    catch(BadHttpRequestException e) when(!c.Response.HasStarted){await Error("请求过大或格式不受支持。",e.StatusCode).ExecuteAsync(c);}
    catch(Exception) when(!c.Response.HasStarted){await Error("本机服务无法完成这一步。",500).ExecuteAsync(c);}
});
foreach(var path in files.Keys)
{
    var item=files[path];
    app.MapGet(path,()=>Results.Bytes(item.Value,item.Mime));
}
SkyPilot.Daily.Guide.QuickStart.Install(app);
void Post(string route,Func<HttpContext,Task<IResult>> handler)=>app.MapPost(route,(Delegate)handler);
Task<Dictionary<string,JsonElement>?> ReadFields(HttpContext c,CancellationToken token,params string[] allowed) => ReadFieldsBounded(c,token,JsonLimit,allowed);
async Task<Dictionary<string,JsonElement>?> ReadFieldsBounded(HttpContext c,CancellationToken token,int limit,params string[] allowed)
{
    if(!(c.Request.ContentType??"").Split(';',2)[0].Equals("application/json",StringComparison.OrdinalIgnoreCase))return null;
    if(c.Request.ContentLength>limit)return null;
    using var m=new MemoryStream();
    byte[] bytes=new byte[1024];
    while(true){
        int n=await c.Request.Body.ReadAsync(bytes,token);
        if(n==0)break;
        if(m.Length+n>limit)return null;
        m.Write(bytes,0,n);
    }
    try{
        using var document=JsonDocument.Parse(m.ToArray(),new JsonDocumentOptions{MaxDepth=4});
        if(document.RootElement.ValueKind!=JsonValueKind.Object)return null;
        var result=new Dictionary<string,JsonElement>(StringComparer.Ordinal);
        foreach(var f in document.RootElement.EnumerateObject()){
            if(!allowed.Contains(f.Name,StringComparer.Ordinal)||!result.TryAdd(f.Name,f.Value.Clone()))return null;
        }
        return result;
    }catch(JsonException){return null;}
}
string? Field(Dictionary<string,JsonElement>? data,string key,int max=180)
{
    if(data is null||!data.TryGetValue(key,out var e)||e.ValueKind!=JsonValueKind.String||e.GetString() is not string v||
       v.Length>max||v.Any(char.IsControl)||v.EnumerateRunes().Any(x=>Rune.GetUnicodeCategory(x)==UnicodeCategory.Format))return null;
    return v;
}
CompareRoutes.Install(app,comparison,ReadFields,Field,Error);
// Parse a single canonical decimal; a malformed or repeated header is NOT a legacy request.
long? AiRevision(HttpContext c)
{
    if(!c.Request.Headers.TryGetValue("X-SkyPilot-AI-Revision",out var raw))return null;
    if(raw.Count==1 && long.TryParse(raw[0],NumberStyles.None,CultureInfo.InvariantCulture,out long n) &&
       n>0 && n.ToString(CultureInfo.InvariantCulture)==raw[0])return n;
    return -1;
}
Post("/api/ai/status",async c=>{
    if ((await ReadFields(c,c.RequestAborted))?.Count!=0) return Error("状态请求只接受空 JSON 对象。");
    return Results.Json(ai.Status());
});
Post("/api/ai/configure",async c=>{
    try {
        var f=await ReadFieldsBounded(c,c.RequestAborted,24*1024,"baseUrl","model","audioModel","key","protocol");
        if(f is null || !f.ContainsKey("baseUrl")||!f.ContainsKey("model")||!f.ContainsKey("audioModel")||!f.ContainsKey("key")||
            f.Values.Any(x=>x.ValueKind!=JsonValueKind.String))return Error("配置需要 baseUrl、model、audioModel、key 四个字符串；可选 protocol。");
        var protocol=f.TryGetValue("protocol",out var selected)?selected.GetString()!:AiAssistant.ChatProtocol;
        return Results.Json(ai.Configure(AiRevision(c),f["baseUrl"].GetString()!,f["model"].GetString()!,f["audioModel"].GetString()!,f["key"].GetString()!,protocol:protocol));
    } catch(AiAssistant.Problem e){return Error(e.Message,e.Status);}
      catch(InvalidOperationException){return Error("配置字段编码无效。");}
});
Post("/api/ai/disconnect",async c=>{
    try {
        if((await ReadFields(c,c.RequestAborted))?.Count!=0)return Error("断开连接只接受空 JSON 对象。");
        return Results.Json(ai.Disconnect(AiRevision(c)));
    } catch(AiAssistant.Problem e){return Error(e.Message,e.Status);}
});
Post("/api/ai/suggest",async c=>{
    try {
        using var operation=ai.Begin(AiRevision(c),c.RequestAborted);
        var f=await ReadFieldsBounded(c,operation.Token,AiAssistant.JsonLimit,"task","text");
        if (f?.Count!=2 || f["task"].ValueKind!=JsonValueKind.String || f["text"].ValueKind!=JsonValueKind.String)
            return Error("AI 请求仅接受 task、text 两个字符串。");
        string task=f["task"].GetString()!, source=f["text"].GetString()!;
        var suggestion=await operation.Adapter.SuggestAsync(task,source,operation.Token);
        operation.Token.ThrowIfCancellationRequested();
        return Results.Json(new{ok=true,suggestion=new{kind=suggestion.Kind,text=suggestion.Text},provider=operation.Adapter.Provider});
    } catch (AiAssistant.Problem problem) { return Error(problem.Message,problem.Status); }
      catch (InvalidOperationException) { return Error("AI 请求文本编码无效。"); }
      catch (OperationCanceledException) { return Error("AI 请求已取消或超时，没有可用草稿。",408); }
});
async Task<IResult> MediaDraft(HttpContext c,bool vision)
{
    try {
        using var op=ai.Begin(AiRevision(c),c.RequestAborted);
        if(c.Request.ContentLength>AiMedia.JsonLimit) return Error("提交过大。素材上限为 1 MiB。",413);
        string[] names=vision?["mime","base64","task"]:["mime","base64"];
        var fields=await ReadFieldsBounded(c,op.Token,AiMedia.JsonLimit,names);
        if(fields?.Count!=names.Length || fields.Values.Any(f=>f.ValueKind!=JsonValueKind.String))
            return Error("请提交单个预览过的素材及所需字段。");
        var mime=fields["mime"].GetString()!; var data=fields["base64"].GetString()!;
        if(vision){
            var suggestion=await op.Adapter.VisionAsync(fields["task"].GetString()!,mime,data,op.Token);
            op.Token.ThrowIfCancellationRequested();
            return Results.Json(new{ok=true,suggestion=new{kind=suggestion.Kind,text=suggestion.Text},provider=op.Adapter.Provider});
        }
        string text=await op.Adapter.TranscribeAsync(mime,data,op.Token);
        op.Token.ThrowIfCancellationRequested();
        return Results.Json(new{ok=true,text,provider=op.Adapter.Provider});
    } catch(AiAssistant.Problem e){return Error(e.Message,e.Status);}
      catch(InvalidOperationException){return Error("请求内容编码无效。");}
      catch(OperationCanceledException){return Error("已取消或超时，没有可用结果。",408);}
}
Post("/api/pptx/read",async c=>{
    try{
        using var operation=localDocx.Begin(c.RequestAborted); // One shared local document slot; global Stop cancels it.
        string encoded=await LocalDocx.ReadEnvelopeAsync(c.Request.ContentType,c.Request.ContentLength,c.Request.Body,operation.Token);
        var content=await Task.Run(()=>LocalPptx.Extract(encoded,operation.Token),operation.Token);
        operation.Token.ThrowIfCancellationRequested();
        return Results.Json(new{ok=true,text=content.Text,slides=content.Slides,hiddenSlides=content.HiddenSlides,paragraphs=content.Paragraphs,provider="local-pptx",limitations=content.Limitations});
    }catch(LocalDocx.Problem problem){return Error(problem.Message.Replace("DOCX","PPTX",StringComparison.Ordinal),problem.Status);}
    catch(OperationCanceledException){return Error("幻灯片正文提取已取消或超时，不返回部分文字。",408);}
});
Post("/api/docx/read",async c=>{
    try{
        using var operation=localDocx.Begin(c.RequestAborted);
        string encoded=await LocalDocx.ReadEnvelopeAsync(c.Request.ContentType,c.Request.ContentLength,c.Request.Body,operation.Token);
        var content=await Task.Run(()=>LocalDocx.Extract(encoded,operation.Token),operation.Token);
        operation.Token.ThrowIfCancellationRequested();
        return Results.Json(new{ok=true,text=content.Text,paragraphs=content.Paragraphs,tableRows=content.TableRows,provider="local-docx",limitations=content.Limitations});
    }catch(LocalDocx.Problem problem){return Error(problem.Message,problem.Status);}
    catch(OperationCanceledException){return Error("正文提取已取消或超时，不返回部分文字。",408);}
});
Post("/api/ocr/status",async c=>{
    if((await ReadFields(c,c.RequestAborted))?.Count!=0)return Error("本机 OCR 状态请求只接受空 JSON 对象。");
    return Results.Json(localOcr.Status());
});
Post("/api/ocr/read",async c=>{
    try{
        using var op=localOcr.Begin(c.RequestAborted);
        if(c.Request.ContentLength>AiMedia.JsonLimit)return Error("图片上限为 1 MiB。",413);
        var fields=await ReadFieldsBounded(c,op.Token,AiMedia.JsonLimit,"mime","base64","language");
        if(fields?.Count!=3||fields.Values.Any(v=>v.ValueKind!=JsonValueKind.String))return Error("只接受此图片的 mime、base64 和 language。");
        var lang=fields["language"].GetString()!;
        string value=await localOcr.ReadAsync(fields["mime"].GetString()!,fields["base64"].GetString()!,lang,op.Token);
        op.Token.ThrowIfCancellationRequested();
        return Results.Json(new{ok=true,text=value,language=lang,provider="local-ocr"});
    }catch(AiAssistant.Problem problem){return Error(problem.Message,problem.Status);}
    catch(OperationCanceledException){return Error("本机 OCR 已取消或超时，没有可用结果。",408);}
    catch(InvalidOperationException){return Error("本机 OCR 请求字段编码无效。");}
});
Post("/api/ai/vision",c=>MediaDraft(c,true));
Post("/api/ai/transcribe",c=>MediaDraft(c,false));
Post("/api/desktop/status",async c=>{
    if((await ReadFields(c,c.RequestAborted))?.Count!=0)return Error("状态请求不接受额外参数。");
    return Results.Json(new{ok=true,enabled=DesktopLaunch.Enabled,entries=DesktopLaunch.Inspect()});
});
Post("/api/desktop/open",async c=>{
    var f=await ReadFields(c,c.RequestAborted,"id");
    var id=Field(f,"id",32);
    if(id is not ("files" or "editor" or "calculator" or "settings"))return Error("不支持的本机应用。");
    c.RequestAborted.ThrowIfCancellationRequested();
    var outcome=DesktopLaunch.Open(id);
    return Results.Json(new{ok=true,status=outcome.Status,message=outcome.Message});
});
IResult DraftReply(NativeDraftHandoff.Reply reply)=>Results.Json(reply.Body,statusCode:reply.Status);
Post("/api/desktop/draft/status",async c=>{
    if((await ReadFields(c,c.RequestAborted))?.Count!=0)return DraftReply(NativeDraftHandoff.Bad("只接受空 JSON 对象。"));
    return DraftReply(nativeDraft.Status());
});
Post("/api/desktop/draft/prepare",async c=>{
    long epoch=nativeDraft.Epoch;
    var f=await ReadFieldsBounded(c,c.RequestAborted,64*1024,"text");
    string? text=null;
    if(f?.Count==1&&f.TryGetValue("text",out var value)&&value.ValueKind==JsonValueKind.String){
        try{text=value.GetString();}catch(InvalidOperationException){}
    }
    c.RequestAborted.ThrowIfCancellationRequested();
    return DraftReply(nativeDraft.Prepare(epoch,text));
});
foreach(string draftAction in new[]{"commit","cancel"})Post("/api/desktop/draft/"+draftAction,async c=>{
    var f=await ReadFields(c,c.RequestAborted,"reviewId");
    string? id;
    try{id=Field(f,"reviewId",32);}catch(InvalidOperationException){id=null;}
    if(id==null||id.Length!=32||id.Any(ch=>!(ch is >= '0' and <= '9' or >= 'a' and <= 'f')))
        return DraftReply(NativeDraftHandoff.Bad("确认编号或请求字段无效。"));
    c.RequestAborted.ThrowIfCancellationRequested();
    return DraftReply(draftAction=="commit"?nativeDraft.Commit(id):nativeDraft.Cancel(id));
});
string CleanFileName(HttpContext c)
{
    string raw=c.Request.Headers["X-SkyPilot-Filename"].ToString();
    if(raw.Length is <1 or >768)return "本机工作簿.xlsx";
    string s=Uri.UnescapeDataString(raw).Trim();
    if(s.Length is <1 or >100||s.Contains('/')||s.Contains('\\')||s.Any(char.IsControl)||
        s.EnumerateRunes().Any(x=>Rune.GetUnicodeCategory(x)==UnicodeCategory.Format)||
        !s.EndsWith(".xlsx",StringComparison.OrdinalIgnoreCase))
        return "本机工作簿.xlsx";
    return s;
}
async Task<IResult> Workbook(HttpContext c, Func<DailyState.Lease,Task<IResult>> run)
{
    if(!await onlyOne.WaitAsync(0))return Error("还有一次工作簿操作在进行，请稍后。",409);
    try{
        using var working=state.Begin(c.RequestAborted);
        return await run(working);
    }
    catch(OperationCanceledException){return Error("这一步已取消，没有输出结果。",409);}
    catch(WorkbookOutputLimitException){return Error("筛选结果已完整预览，但生成的工作簿超过安全导出上限。请缩小范围；没有下载部分结果。",422);}
    catch(InvalidDataException e) when(e.Message is "在指定可见工作表中未找到该仓库的精确名称。" or "源工作簿已变化，请重新选择。" or "源工作簿已变化，请重新预览。"){
        return Error(e.Message,422);
    }
    catch(Exception e) when(e is IOException or InvalidDataException or UnauthorizedAccessException or
        FormatException or InvalidOperationException or ArgumentException or System.Xml.XmlException
        or DocumentFormat.OpenXml.Packaging.OpenXmlPackageException){
        return Error("工作簿无法安全读取。请检查是否是无宏 .xlsx，以及库存表头、工作表和仓库名是否正确。",422);
    }
    finally{onlyOne.Release();}
}
Post("/api/workbook/import",(HttpContext c)=>Workbook(c,async lease=>{
    // An authenticated attempt to replace the workbook invalidates the old scope,
    // including when the replacement fails before parsing.
    var item=state.NewBookFile(lease);
    bool kept=false;
    try{
        var mime=(c.Request.ContentType??"").Split(';',2)[0];
        if(mime!=Xlsx&&mime!="application/octet-stream")return Error("只接受 .xlsx 文件。",415);
        if(c.Request.ContentLength==0||c.Request.ContentLength>InventoryWorkbook.MaxUploadBytes)
            return Error("文件为空或超过 16 MiB 上限。",413);
        long total=0;
        var options=new FileStreamOptions{Mode=FileMode.CreateNew,Access=FileAccess.Write,Share=FileShare.None,
            Options=FileOptions.Asynchronous|FileOptions.SequentialScan};
        if(OperatingSystem.IsLinux())options.UnixCreateMode=UnixFileMode.UserRead|UnixFileMode.UserWrite;
        using(var file=new FileStream(state.Absolute(item.FileName),options)){
            var buf=new byte[64*1024];
            try{
                while(true){
                    int n=await c.Request.Body.ReadAsync(buf,lease.Token);
                    if(n==0)break;
                    total+=n;
                    if(total>InventoryWorkbook.MaxUploadBytes)return Error("文件超过 16 MiB 上限。",413);
                    await file.WriteAsync(buf.AsMemory(0,n),lease.Token);
                }
            }finally{Array.Clear(buf);}
        }
        if(total==0)return Error("文件为空。",413);
        var index=await Task.Run(()=>office.Identify(item.FileName,lease.Token),lease.Token);
        lease.Token.ThrowIfCancellationRequested();
        string name=CleanFileName(c);
        if(!state.Install(lease,item,index.SourceSha256,name))return Error("文件范围已经作废。",409);
        kept=true;
        return Results.Json(new{ok=true,bookId=item.Id,filename=name,sheets=index.Sheets.Select(x=>x.Name),warehousesBySheet=index.Sheets.ToDictionary(x=>x.Name,x=>x.Warehouses,StringComparer.Ordinal),warnings=index.Warnings});
    }finally{if(!kept)state.Remove(item.FileName);}
}));
Post("/api/workbook/preview",(HttpContext c)=>Workbook(c,async lease=>{
    var f=await ReadFields(c,lease.Token,"bookId","worksheet","warehouse");
    string? id=Field(f,"bookId",64), sheet=Field(f,"worksheet",31), warehouse=Field(f,"warehouse");
    if(f?.Count!=3||id is null||sheet is null||warehouse is null)return Error("预览需要当前文件、工作表和仓库筛选。");
    if(state.GetBook(lease,id) is not { } book)return Error("工作簿已更换，请重新选文件。",409);
    state.ClearView(lease);
    if(warehouse.Length!=0&&string.IsNullOrWhiteSpace(warehouse))
        return Error("仓库筛选不能全是空白。要查看全部，请清空该字段。");
    var snapshot=await Task.Run(()=>office.Preview(book.FileName,book.SourceHash,sheet,warehouse,lease.Token),lease.Token);
    lease.Token.ThrowIfCancellationRequested();
    string? viewId=state.InstallView(lease,book,snapshot);
    if(viewId is null)return Error("预览已经失效。",409);
    return Results.Json(new{
        ok=true,viewId,view=new{
            sheet=snapshot.SheetName,warehouse=snapshot.Warehouse,rowCount=snapshot.Rows.Length,
            hiddenRows=snapshot.HiddenRows,unknownRows=snapshot.Rows.Count(r=>r.Quantity is null),
            units=snapshot.UnitBalances.Select(x=>new{unit=x.Unit,knownTotal=x.ExactSumOfKnown,knownRows=x.KnownRows,unknownRows=x.UnknownRows}),
            rows=snapshot.Rows.Take(60).Select(r=>new{sourceRow=r.SourceRow,warehouse=r.Warehouse,product=r.Product,unit=r.Unit,quantity=r.ExactQuantity,note=r.Note}),
            warnings=snapshot.Warnings
        }});
}));
Post("/api/workbook/clear",async (HttpContext c)=>{
    var f=await ReadFields(c,c.RequestAborted);
    if(f?.Count!=0)return Error("清除工作簿请求无效。");
    state.Stop(); // Workbook scope only; optional browser practice remains independent.
    return Results.Json(new{ok=true});
});
Post("/api/workbook/revoke-view",async (HttpContext c)=>{
    var f=await ReadFields(c,c.RequestAborted,"bookId","viewId");
    string? id=Field(f,"bookId",64),view=Field(f,"viewId",64);
    if(f?.Count!=2||id is null||view is null)return Error("预览取消请求无效。");
    state.RevokeView(id,view);
    return Results.Json(new{ok=true});
});
Post("/api/workbook/export",(HttpContext c)=>Workbook(c,async lease=>{
    var f=await ReadFields(c,lease.Token,"bookId","viewId");
    string? id=Field(f,"bookId",64), viewId=Field(f,"viewId",64);
    if(f?.Count!=2||id is null||viewId is null)return Error("下载需要当前预览的确认。");
    if(state.TakeView(lease,id,viewId) is not { } record)return Error("预览已作废或已经下载；请重新预览。",409);
    byte[] bytes=await Task.Run(()=>office.RenderVerified(record.Book.FileName,record.Preview,lease.Token),lease.Token);
    lease.Token.ThrowIfCancellationRequested();
    if(!state.IsCurrent(lease))return Error("下载已经取消。",409);
    return Results.File(bytes,Xlsx,"SkyPilot-库存结果.xlsx",enableRangeProcessing:false);
}));
Post("/api/stop",async (HttpContext c)=>{
    var f=await ReadFields(c,c.RequestAborted);
    if(f?.Count!=0)return Error("停止操作需使用本机页面。");
    lock(browserSync){state.Stop();browser.Stop();comparison.Stop();ai.Stop();nativeDraft.Stop();localOcr.Stop();localDocx.Stop();}
    return Results.Json(new{ok=true});
});
Post("/api/browser/start",async (HttpContext c)=>{
    using var lease=state.Begin(c.RequestAborted);
    var f=await ReadFields(c,lease.Token,"alternate");
    if(f?.Count!=1||!f.TryGetValue("alternate",out var b)||b.ValueKind is not (JsonValueKind.True or JsonValueKind.False))
        return Error("目前只能打开合成本机练习页。");
    try{lock(browserSync){
        if(!state.IsCurrent(lease))return Error("本机练习已取消。",409);
        var (url,pair)=browser.Start(b.GetBoolean());return Results.Json(new{ok=true,url,pair});
    }}
    catch(Exception ex) when(ex is System.Net.Sockets.SocketException or IOException or InvalidOperationException or UnauthorizedAccessException){
        return Error("本机练习端口无法使用，未改用其他网站或浏览器权限。",409);
    }
});
Post("/api/browser/poll",async (HttpContext c)=>{
    if((await ReadFields(c,c.RequestAborted))?.Count!=0)return Error("回执格式不受支持。");
    lock(browserSync)return Results.Json(new{ok=true,summary=browser.Poll()});
});
Post("/api/browser/stop",async (HttpContext c)=>{
    if((await ReadFields(c,c.RequestAborted))?.Count!=0)return Error("停止练习请求不受支持。");
    lock(browserSync)browser.Stop();
    return Results.Json(new{ok=true});
});
Post("/api/browser/manual",async (HttpContext c)=>{
    var f=await ReadFields(c,c.RequestAborted,"receipt");
    string? receipt=Field(f,"receipt",300);
    if(f?.Count!=1||receipt is null)return Error("回执格式不受支持。");
    lock(browserSync)return browser.TryManualReceipt(receipt,out var summary)
        ? Results.Json(new{ok=true,summary})
        : Error("回执不属于当前练习轮次、已使用或已停止。",409);
});
try{
    await app.StartAsync();
    var addresses=app.Services.GetRequiredService<IServer>().Features.Get<IServerAddressesFeature>()?.Addresses.ToArray()??[];
    if(addresses.Length!=1||!Uri.TryCreate(addresses[0],UriKind.Absolute,out var u)||u.Scheme!="http"||u.Host!="127.0.0.1"||u.Port<1024)
        throw new InvalidOperationException("unexpected address");
    Console.WriteLine("SKYPILOT_READY http://127.0.0.1:"+u.Port.ToString(CultureInfo.InvariantCulture)+"/");
    Console.Out.Flush();
    await app.WaitForShutdownAsync();
    return 0;
}catch(Exception ex) when(ex is IOException or InvalidOperationException or UnauthorizedAccessException){
    Console.Error.WriteLine("本机助手未启动；没有开放外部监听。");return 2;
}finally{await app.DisposeAsync();}
