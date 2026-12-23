using System.Net;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace SkyPilot.Daily.Browser;

// Pure fixed-schema boundary. No page text, input, URL, geometry, instruction or device identifiers.
internal static class PracticeProtocol
{
    public const string OriginAuthority = "127.0.0.1:39817";
    public const string Path = "/skypilot-practice-v1";
    public const string Origin = "http://" + OriginAuthority;
    public const string Address = Origin + Path;
    public const string ReceiptPath = Path + "/receipt";
    public const string ReceiptAddress = Origin + ReceiptPath;
    private const int MaxBody = 440;
    private static readonly UTF8Encoding Utf8 = new(false,true);
    public const string Schema = "skypilot.practice.v1";
    public static bool IsId(string? s) => s is { Length:16 } && s.All(c => char.IsAsciiHexDigitUpper(c));
    public static string NextId() => Convert.ToHexString(RandomNumberGenerator.GetBytes(8));

    public static string Page(string pair,string run,bool alternate)
    {
        if(!IsId(pair)||!IsId(run))throw new ArgumentException("Invalid practice identifier");
        return $$"""
<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>SkyPilot 本地练习页</title><meta id="skypilot-pair-v1" content="{{pair}}" data-run="{{run}}" data-expires="{{DateTimeOffset.UtcNow.AddMinutes(5).ToUnixTimeMilliseconds().ToString(System.Globalization.CultureInfo.InvariantCulture)}}"></head>
<body><main id="skypilot-demo"><button type="button" id="inventory"{{(alternate?" disabled":"")}}>盘点预览</button>
<button type="button" id="report"{{(alternate?"":" disabled")}}>导出报告</button>
<button type="button" id="filter" hidden>筛选仓库</button></main></body></html>
""";
    }

    public static bool AcceptHeaders(string h)
    {
        if(h.Length is < 30 or > 8192 || h.Any(c=>c is not ('\r' or '\n') && (c < 32 || c > 126)))return false;
        var lines=h.Split("\r\n",StringSplitOptions.None);
        if(lines.Length is <4 or >80 || lines[^1]!="" || lines[^2]!="" || lines[0]!="GET "+Path+" HTTP/1.1")return false;
        bool host=false;
        var metadata=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(string line in lines[1..^2])
        {
            int i=line.IndexOf(':');
            if(i<=0||line.Contains('\r')||line.Contains('\n'))return false;
            var name=line[..i];var value=line[(i+1)..].Trim(' ');
            if(name.Any(c=>!char.IsAsciiLetterOrDigit(c)&&c!='-'))return false;
            if(name.Equals("Host",StringComparison.OrdinalIgnoreCase))
            {if(host||value!=OriginAuthority)return false;host=true;}
            if(name.Equals("Origin",StringComparison.OrdinalIgnoreCase)||name.Equals("Cookie",StringComparison.OrdinalIgnoreCase)||
               name.Equals("Authorization",StringComparison.OrdinalIgnoreCase)||name.Equals("Transfer-Encoding",StringComparison.OrdinalIgnoreCase)||
               name.Equals("Content-Length",StringComparison.OrdinalIgnoreCase)||name.Equals("Referer",StringComparison.OrdinalIgnoreCase)||
               name.Equals("Upgrade",StringComparison.OrdinalIgnoreCase)||name.Equals("Proxy-Authorization",StringComparison.OrdinalIgnoreCase)||
               name.Equals("Purpose",StringComparison.OrdinalIgnoreCase)||name.Equals("Sec-Purpose",StringComparison.OrdinalIgnoreCase))return false;
            if(name.Equals("Sec-Fetch-Site",StringComparison.OrdinalIgnoreCase)||name.Equals("Sec-Fetch-Mode",StringComparison.OrdinalIgnoreCase)||
                name.Equals("Sec-Fetch-Dest",StringComparison.OrdinalIgnoreCase)||name.Equals("Sec-Fetch-User",StringComparison.OrdinalIgnoreCase))
                if(!metadata.TryAdd(name,value))return false;
        }
        if(!host)return false;
        if(!metadata.TryGetValue("Sec-Fetch-Site",out string? site)||site is "none" or "same-origin")return true;
        // The workbench runs on another loopback port. A trusted link opens a
        // top-level document with same-site metadata; no general same-site GET.
        return site=="same-site"&&metadata.TryGetValue("Sec-Fetch-Mode",out var mode)&&mode=="navigate"&&
            metadata.TryGetValue("Sec-Fetch-Dest",out var dest)&&dest=="document"&&
            metadata.TryGetValue("Sec-Fetch-User",out var user)&&user=="?1";
    }
    private static int TransferLength(string h)
    {
        if(h.Length is <30 or >8192||h.Any(c=>c is not ('\r' or '\n')&&(c<32||c>126)))return -1;
        var lines=h.Split("\r\n",StringSplitOptions.None);
        if(lines.Length is <10 or >40||lines[^1]!=""||lines[^2]!=""||lines[0]!="POST "+ReceiptPath+" HTTP/1.1")return -1;
        var fields=new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
        foreach(string line in lines[1..^2])
        {
            int i=line.IndexOf(':');
            if(i<=0||line.Contains('\r')||line.Contains('\n'))return -1;
            string name=line[..i].ToLowerInvariant(),value=line[(i+1)..].Trim(' ');
            if(name is not ("host" or "origin" or "content-length" or "content-type" or "sec-fetch-site" or "sec-fetch-mode" or "sec-fetch-dest" or
                "connection" or "accept" or "user-agent" or "accept-encoding" or "accept-language" or "sec-ch-ua" or "sec-ch-ua-mobile" or "sec-ch-ua-platform" or
                "cache-control" or "pragma" or "priority")||!fields.TryAdd(name,value))return -1;
        }
        bool Has(string key,string value)=>fields.TryGetValue(key,out var v)&&v==value;
        if(!Has("Host",OriginAuthority)||!Has("Origin",Origin)||!Has("Content-Type","application/json")||
            !Has("Sec-Fetch-Site","same-origin")||!Has("Sec-Fetch-Mode","same-origin")||!Has("Sec-Fetch-Dest","empty")||
            !fields.TryGetValue("Content-Length",out string? length)||length.Length is <1 or >3||length.Any(c=>!char.IsAsciiDigit(c))||
            !int.TryParse(length,System.Globalization.CultureInfo.InvariantCulture,out int n)||n is <1 or >MaxBody)return -1;
        return n;
    }

    public static bool TryTransfer(string text,string pair,string run,out string receipt)
    {
        receipt="";
        if(text.Length is <1 or >MaxBody||!IsId(pair))return false;
        try{
            using var json=JsonDocument.Parse(text,new JsonDocumentOptions{MaxDepth=4});
            if(json.RootElement.ValueKind!=JsonValueKind.Object)return false;
            string? p=null,r=null;
            foreach(var field in json.RootElement.EnumerateObject())
            {
                if(field.Name=="pair"&&p is null&&field.Value.ValueKind==JsonValueKind.String)p=field.Value.GetString();
                else if(field.Name=="receipt"&&r is null&&field.Value.ValueKind==JsonValueKind.Object)r=field.Value.GetRawText();
                else return false;
            }
            if(p!=pair||!TryReceipt(r,run,out _))return false;
            receipt=r!;return true;
        }catch(JsonException){return false;}
    }

    // Only the owned GET and guarded, small receipt POST. All responses are fixed; no
    // redirects/CORS/file mapping, no body on an unaccepted route, no exception reflection.
    public static async Task Respond(Stream input,Stream output,string page,CancellationToken ct,Func<string,bool>? receive=null)
    {
        byte[] buf=new byte[8192];int used=0;bool ok=false,sent=false;
        while(used<buf.Length)
        {
            int n=await input.ReadAsync(buf.AsMemory(used),ct).ConfigureAwait(false);
            if(n==0)break;used+=n;
            int end=buf.AsSpan(0,used).IndexOf("\r\n\r\n"u8);
            if(end<0)continue;
            int start=end+4;
            string header=Encoding.Latin1.GetString(buf,0,start);
            if(start==used&&AcceptHeaders(header)){ok=true;break;}
            int len=receive is null?-1:TransferLength(header);
            if(len<0||used-start>len)break;
            var payload=new byte[len];int count=used-start;
            Array.Copy(buf,start,payload,0,count);
            while(count<len)
            {
                int chunk=await input.ReadAsync(payload.AsMemory(count),ct).ConfigureAwait(false);
                if(chunk==0)break;
                count+=chunk;
            }
            if(count==len&&!ct.IsCancellationRequested)
            {
                try{sent=receive!(Utf8.GetString(payload));}catch(DecoderFallbackException){}
            }
            break;
        }
        byte[] body=ok?Encoding.UTF8.GetBytes(page):sent?"Accepted."u8.ToArray():"Not available."u8.ToArray();
        string status=ok||sent?"200 OK":"403 Forbidden";
        string mime=ok?"text/html; charset=utf-8":"text/plain";
        string connect=ok&&receive is not null?"; connect-src "+ReceiptAddress:"";
        byte[] head=Encoding.ASCII.GetBytes($"HTTP/1.1 {status}\r\nContent-Type: {mime}\r\nContent-Length: {body.Length}\r\nCache-Control: no-store\r\nConnection: close\r\nX-Content-Type-Options: nosniff\r\nX-Frame-Options: DENY\r\nReferrer-Policy: no-referrer\r\nContent-Security-Policy: default-src 'none'; frame-ancestors 'none'; form-action 'none'; base-uri 'none'{connect}\r\n\r\n");
        await output.WriteAsync(head,ct).ConfigureAwait(false);
        await output.WriteAsync(body,ct).ConfigureAwait(false);
    }

    public static bool TryReceipt(string? text,string run,out string summary)
    {
        summary="";
        if(text is null||text.Length is <10 or >300||!IsId(run))return false;
        try
        {
            using var json=JsonDocument.Parse(text,new JsonDocumentOptions{MaxDepth=2});
            if(json.RootElement.ValueKind!=JsonValueKind.Object)return false;
            var fields=new Dictionary<string,string>(StringComparer.Ordinal);
            foreach(var p in json.RootElement.EnumerateObject())
            {
                if(p.Name is not ("schema" or "run" or "inventory" or "report" or "filter")||
                    p.Value.ValueKind!=JsonValueKind.String||!fields.TryAdd(p.Name,p.Value.GetString()!))return false;
            }
            if(fields.Count!=5||fields["schema"]!=Schema||fields["run"]!=run)return false;
            string? State(string k)=>fields[k] switch{"enabled"=>"可用","disabled"=>"禁用","unavailable"=>"不可见或未能确认",_=>null};
            var a=State("inventory");var b=State("report");var c=State("filter");
            if(a is null||b is null||c is null)return false;
            summary=$"盘点预览：{a}；导出报告：{b}；筛选仓库：{c}。";return true;
        }
        catch(JsonException){return false;}
    }
}

internal sealed class ReceiptGate(string run,Func<bool> live)
{
    private readonly object sync=new();private bool used;
    public bool Consume(string? text,out string summary)
    {
        lock(sync){summary="";
            if(!live()||used||!PracticeProtocol.TryReceipt(text,run,out summary))return false;
            used=true;return true;}
    }
}

internal sealed class PracticeSession : IDisposable
{
    private readonly CancellationTokenSource stop=new();
    private readonly TcpListener listener=new(IPAddress.Loopback,39817);
    private readonly long until=Environment.TickCount64+300_000;
    private int disposed;
    private readonly object sync=new();private readonly ReceiptGate receipts;
    private string? pending;
    public string Pair {get;}=PracticeProtocol.NextId();
    public string Run {get;}=PracticeProtocol.NextId();
    public bool Live => Volatile.Read(ref disposed)==0 && Environment.TickCount64<until;
    public PracticeSession(bool alternate)
    {
        receipts=new(Run,()=>Live);
        // Never bind wildcard/IPv6/external. No fallback if the dedicated port is occupied.
        listener.Server.ExclusiveAddressUse=true;
        try{listener.Start(2);}catch{listener.Stop();stop.Dispose();throw;}
        string page=PracticeProtocol.Page(Pair,Run,alternate);
        stop.CancelAfter(TimeSpan.FromMinutes(5));
        _=Listen(page,stop.Token);
    }
    private async Task Listen(string page,CancellationToken token)
    {
        try
        {
            while(!token.IsCancellationRequested && Live)
            {
                using var client=await listener.AcceptTcpClientAsync(token).ConfigureAwait(false);
                if(client.Client.RemoteEndPoint is not IPEndPoint ep || !IPAddress.Loopback.Equals(ep.Address))continue;
                using var io=CancellationTokenSource.CreateLinkedTokenSource(token);
                io.CancelAfter(TimeSpan.FromSeconds(2));
                try{using var stream=client.GetStream();await PracticeProtocol.Respond(stream,stream,page,io.Token,ReceiveTransfer).ConfigureAwait(false);}
                catch(Exception e) when(e is IOException or OperationCanceledException or ObjectDisposedException or SocketException){}
            }
        }
        catch(Exception e) when(e is ObjectDisposedException or SocketException or OperationCanceledException){}
        finally{Dispose();}
    }
    public bool Consume(string text,out string summary)
    {
        lock(sync){
            summary="";
            return receipts.Consume(text,out summary);
        }
    }
    private bool ReceiveTransfer(string json)
    {
        lock(sync){
            if(!Live||!PracticeProtocol.TryTransfer(json,Pair,Run,out string receipt)||!receipts.Consume(receipt,out string summary))return false;
            pending=summary;
            return true;
        }
    }
    public string? TakeTransfer()
    {
        lock(sync){var result=Live?pending:null;pending=null;return result;}
    }
    public void Dispose()
    {
        lock(sync){if(Interlocked.Exchange(ref disposed,1)!=0)return;pending=null;}
        stop.Cancel();listener.Stop();stop.Dispose();
    }
}
