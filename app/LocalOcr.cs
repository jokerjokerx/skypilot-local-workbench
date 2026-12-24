using System.ComponentModel;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;

// Independent of all configured model providers. No input path, executable, arguments,
// URL, fallback, environment settings or asset discovery are exposed by either route.
internal sealed class LocalOcr:IDisposable {
    internal static bool Supported(string language)=>language is "eng" or "chi_sim" or "chi_tra";
    private static readonly string[] Allowed=["eng","chi_sim","chi_tra"];
    internal const string Unavailable="本机未找到可信的系统 Tesseract 和可用字库；不会联网或自动安装。";
    private readonly object gate=new();
    private CancellationTokenSource? active;
    private bool disposed;
    internal interface IEngine {
        bool Available(string language);
        Task<string> ReadAsync(byte[] pixels,string language,CancellationToken token);
    }
    private readonly IEngine engine;
    internal LocalOcr():this(new TesseractLocal()){}
    internal LocalOcr(IEngine engine)=>this.engine=engine;
    internal object Status(){
        string[] languages=Allowed.Where(engine.Available).ToArray();
        return new{ok=true,available=languages.Length!=0,languages,reason=languages.Length!=0?"":Unavailable};
    }
    internal sealed class Lease(LocalOcr owner,CancellationTokenSource cts):IDisposable{
        internal CancellationToken Token {get;}=cts.Token;
        public void Dispose()=>owner.Finish(cts);
    }
    internal Lease Begin(CancellationToken client){
        lock(gate){
            if(disposed)throw new AiAssistant.Problem(503,"本机 OCR 已停止。");
            if(active!=null)throw new AiAssistant.Problem(429,"一次只识读一张图片；当前识读尚未结束。");
            active=CancellationTokenSource.CreateLinkedTokenSource(client);
            active.CancelAfter(TimeSpan.FromSeconds(15)); // Includes reading the request body.
            return new Lease(this,active);
        }
    }
    private void Finish(CancellationTokenSource cts){lock(gate){if(active==cts)active=null;cts.Dispose();}}
    internal void Stop(){lock(gate){active?.Cancel();}}
    public void Dispose(){lock(gate){disposed=true;active?.Cancel();}}
    internal async Task<string> ReadAsync(string mime,string encoded,string language,CancellationToken token){
        if(!Supported(language))throw new AiAssistant.Problem(400,"只接受一个明确的识读语言：英语、简体中文或繁体中文。");
        if(mime is not ("image/png" or "image/jpeg"))throw new AiAssistant.Problem(400,"只接受本次预览中的静态 PNG/JPEG。");
        token.ThrowIfCancellationRequested();
        byte[] data=AiMedia.Decode(encoded);
        try{
            var (w,h)=AiMedia.InspectImage(mime,data,token);
            if(w>2048||h>2048||(long)w*h>4_194_304)throw new AiAssistant.Problem(400,"请使用最长边不超过 2048 像素的图片预览。");
            if(!engine.Available(language))throw new AiAssistant.Problem(503,"所选字库或系统引擎未通过本机验证；未改用其他语言或模型。");
            string result=await engine.ReadAsync(data,language,token);
            token.ThrowIfCancellationRequested();
            return result;
        }finally{CryptographicOperations.ZeroMemory(data);}
    }
}
internal sealed class TesseractLocal:LocalOcr.IEngine {
    internal const string Binary="/usr/bin/tesseract",Data="/usr/share/tesseract-ocr/5/tessdata";
    internal const int OutputCap=32*1024,StderrCap=4096;
    private static readonly string[] Dirs=["/","/usr","/usr/bin","/usr/share","/usr/share/tesseract-ocr","/usr/share/tesseract-ocr/5",Data];
    [StructLayout(LayoutKind.Explicit,Size=256)] private struct Stat{
        [FieldOffset(0)] public uint Mask;[FieldOffset(20)]public uint Uid;[FieldOffset(28)]public ushort Mode;[FieldOffset(40)]public ulong Size;
    }
    [StructLayout(LayoutKind.Sequential)] private struct Limits{public ulong Current,Max;}
    [DllImport("libc",SetLastError=true)] private static extern int statx(int dir,string name,int flags,uint mask,out Stat st);
    [DllImport("libc")] private static extern uint getuid();
    [DllImport("libc")] private static extern uint geteuid();
    [DllImport("libc",SetLastError=true)]private static extern int prlimit64(int pid,int resource,ref Limits lim,IntPtr previous);
    internal static bool Trusted(uint owner,ushort mode,bool dir,bool executable){
        if(owner!=0||(mode&0x12)!=0||(mode&0xf000)!=(dir?0x4000:0x8000))return false;
        if(dir)return (mode&1)!=0;
        return (mode&0xc00)==0 && (executable?(mode&1)!=0:(mode&4)!=0);
    }
    private static bool One(string path,bool dir,bool executable=false){
        // Absolute paths are fixed. Every preceding directory must be root-owned and not
        // group/other-writable; AT_SYMLINK_NOFOLLOW checks the final component separately.
        if(statx(-100,path,0x100,0x7ff,out var s)!=0 || (s.Mask&0x20b)!=0x20b || !Trusted(s.Uid,s.Mode,dir,executable))return false;
        return dir || (s.Size>0 && s.Size<=(executable?64UL:128UL)*1024UL*1024UL);
    }
    private static string? ModelFile(string language)=>language switch {
        "eng"=>Data+"/eng.traineddata", "chi_sim"=>Data+"/chi_sim.traineddata","chi_tra"=>Data+"/chi_tra.traineddata", _=>null
    };
    public bool Available(string language){
        string? model=ModelFile(language);if(model==null)return false;
        try{return OperatingSystem.IsLinux()&&RuntimeInformation.ProcessArchitecture==Architecture.X64 &&
            geteuid()!=0&&geteuid()==getuid() && Dirs.All(d=>One(d,true)) &&
            One(Binary,false,true)&&One(model,false);
        }catch(Exception e) when(e is DllNotFoundException or EntryPointNotFoundException or PlatformNotSupportedException){return false;}
    }
    internal static ProcessStartInfo FixedStart(string language){
        string flag=language switch{"eng"=>"eng","chi_sim"=>"chi_sim","chi_tra"=>"chi_tra",_=>throw new AiAssistant.Problem(400,"不支持此识读语言。")};
        var si=new ProcessStartInfo(Binary){WorkingDirectory="/",UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true};
        si.Environment.Clear();si.Environment["LC_ALL"]="C";si.Environment["OMP_THREAD_LIMIT"]="1";
        foreach(var arg in new[]{"stdin","stdout","--tessdata-dir",Data,"-l",flag,"--psm","6"})si.ArgumentList.Add(arg);
        return si;
    }
    internal static async Task<byte[]> ReadBoundedAsync(Stream s,int limit,CancellationToken ct){
        using var buffer=new MemoryStream();byte[] block=new byte[4096];
        try{for(;;){
            int n=await s.ReadAsync(block,ct);if(n==0)return buffer.ToArray();
            if(buffer.Length+n>limit)throw new AiAssistant.Problem(422,"识读输出过长，未返回截断结果。请裁小图片后重试。");
            buffer.Write(block,0,n);
        }}finally{CryptographicOperations.ZeroMemory(block);if(buffer.TryGetBuffer(out var inner)&&inner.Array!=null)CryptographicOperations.ZeroMemory(inner.Array);}
    }
    private static void LimitsBeforeInput(Process p){
        foreach(var (kind,n) in new (int,ulong)[]{(0,4),(1,0),(4,0),(9,512UL<<20)}){
            var lim=new Limits{Current=n,Max=n};
            if(prlimit64(p.Id,kind,ref lim,IntPtr.Zero)!=0)throw new AiAssistant.Problem(503,"无法限制系统 OCR 进程，未提交图片。");
        }
    }
    private static void Kill(Process p){
        try{if(!p.HasExited)p.Kill();}catch(Exception e) when(e is Win32Exception or InvalidOperationException or NotSupportedException){}
    }
    public Task<string> ReadAsync(byte[] pixels,string language,CancellationToken token){
        if(!Available(language))throw new AiAssistant.Problem(503,LocalOcr.Unavailable);
        return RunFixed(pixels,language,token);
    }
#if SKYPILOT_OCR_SELFTEST
    // Available ONLY in the source-linked test executable. No environment, URL or CLI switch in production.
    internal static Task<string> RealSyntheticFixtureOnly(byte[] pixels,CancellationToken token){
        if(Convert.ToHexStringLower(SHA256.HashData(pixels))!="84135871252ad5effcba1b7c0e4d986413ba38037e79513c55f15a43d7660602")
            throw new InvalidOperationException("Synthetic shipped fixture only.");
        if(!new TesseractLocal().Available("eng")){
            // The user-namespace maps OS owners; test only with the two known cloud-image bytes.
            // This is not used by the product; do not promote hash matching to its trust policy.
            if(Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Binary)))!="74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b" ||
               Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Data+"/eng.traineddata")))!="7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2")
                throw new InvalidOperationException("Neither trusted install nor pinned synthetic test environment.");
        }
        return RunFixed(pixels,"eng",token);
    }
    // CJK data and fixture images are explicitly prepared by the test operator; they are
    // never installed or included in the product. The test cannot select a path or exe.
    internal static Task<string> RealSyntheticCjkOnly(string sample,CancellationToken token){
        var (language,pin)=sample switch {
            "sim_card"=>("chi_sim","242c77bc2b3507a43c7a1676ee1a71d3cc10d7ce2480f21ddd979ea6604493de"),
            "sim_holdout"=>("chi_sim","a114e86b168969f1035c4604c4afa2f06789e38a6559d8d8642a909ac0c24887"),
            "tra_card"=>("chi_tra","f164ba31a718c28fffff35dab0af14cd19c9ab133186795a297469b955adfc2a"),
            "sim_tiny"=>("chi_sim","3728324dbff936ef36a4bb7d9e8f678f17ec91a52d5248501ebc9f530a9dd431"),
            "sim_rotated"=>("chi_sim","d5ffaa4c123b71a83ae2adc497c9c992a104382674de8876a198e1a8216535c8"),
            _=>throw new InvalidOperationException("Unknown authored fixture.")
        };
        string dir=Path.Combine(AppContext.BaseDirectory,"pinned-cjk-testdata");
        byte[] pixels=File.ReadAllBytes(Path.Combine(dir,sample+".png"));
        string ModelPin(string l)=>l=="chi_sim"?"a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730":"529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b";
        if(Convert.ToHexStringLower(SHA256.HashData(pixels))!=pin ||
            Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Binary)))!="74b76a5b994adcc18be362bf64ed5118082b2401d5d9a35242e92fc4c62e2b4b" ||
            Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(Path.Combine(dir,language+".traineddata"))))!=ModelPin(language))
            throw new InvalidOperationException("Pinned public model, known binary and synthetic fixture required.");
        return RunFixed(pixels,language,token,true);
    }
#endif
    private static async Task<string> RunFixed(byte[] pixels,string language,CancellationToken token
#if SKYPILOT_OCR_SELFTEST
        ,bool syntheticCjk=false
#endif
    ){
        token.ThrowIfCancellationRequested(); using var timer=CancellationTokenSource.CreateLinkedTokenSource(token);
        timer.CancelAfter(TimeSpan.FromSeconds(6));var ct=timer.Token;
        var info=FixedStart(language);
#if SKYPILOT_OCR_SELFTEST
        if(syntheticCjk)info.ArgumentList[3]=Path.Combine(AppContext.BaseDirectory,"pinned-cjk-testdata");
#endif
        using var p=new Process{StartInfo=info};bool started=false;
        byte[]? stdout=null,stderr=null;
        try{
            if(!p.Start())throw new AiAssistant.Problem(503,LocalOcr.Unavailable);
            started=true;using var kill=ct.Register(()=>Kill(p));
            LimitsBeforeInput(p);ct.ThrowIfCancellationRequested();
            async Task<T> Guard<T>(Task<T> stage){try{return await stage;}catch{Kill(p);throw;}}
            async Task<int> Send(){
                try{await p.StandardInput.BaseStream.WriteAsync(pixels,ct);await p.StandardInput.BaseStream.FlushAsync(ct);return 0;}
                finally{p.StandardInput.Close();}
            }
            var output=Guard(ReadBoundedAsync(p.StandardOutput.BaseStream,OutputCap,ct));
            var errors=Guard(ReadBoundedAsync(p.StandardError.BaseStream,StderrCap,ct));var send=Guard(Send());
            try{await Task.WhenAll(output,errors,send,p.WaitForExitAsync(ct));}
            finally{if(output.IsCompletedSuccessfully)stdout=output.Result;if(errors.IsCompletedSuccessfully)stderr=errors.Result;}
            ct.ThrowIfCancellationRequested();
            if(p.ExitCode!=0)throw new AiAssistant.Problem(422,"系统 OCR 未能识读这张图片，没有返回结果。");
            string value=new UTF8Encoding(false,true).GetString(stdout!).TrimEnd('\r','\n','\f');
            if(value.Any(c=>(char.IsControl(c)&&c is not ('\n' or '\r' or '\t'))||c is '\u061c' or '\u200e' or '\u200f' or >= '\u202a' and <= '\u202e' or >= '\u2066' and <= '\u2069'))
                throw new AiAssistant.Problem(422,"识读结果含有不支持的控制符。");
            return value;
        }catch(Exception) when(ct.IsCancellationRequested){throw new OperationCanceledException(ct);}
        catch(Exception e) when(e is Win32Exception or IOException or InvalidOperationException or DecoderFallbackException or DllNotFoundException or EntryPointNotFoundException){
            throw new AiAssistant.Problem(503,"本机 OCR 未能返回有效文字，未切换到其他服务。");
        }finally{
            if(started){Kill(p);try{await p.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(2));}catch(TimeoutException){}}
            if(stdout!=null)CryptographicOperations.ZeroMemory(stdout);if(stderr!=null)CryptographicOperations.ZeroMemory(stderr);
        }
    }
}
