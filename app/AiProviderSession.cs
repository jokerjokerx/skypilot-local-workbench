// A session owns a single immutable adapter for each configuration generation. Inference obtains
// a lease atomically with the revision check. Reconfiguration cannot redirect an accepted request.
// A retired adapter is cancelled immediately and disposed only after its last lease is returned.
internal sealed class AiProviderSession(AiAssistant startup) : IDisposable
{
    private readonly object gate=new();
    internal sealed class Entry(AiAssistant adapter)
    {
        internal readonly AiAssistant Adapter=adapter;
        internal int References=1;
    }
    private Entry current=new(startup);
    private long revision=1;
    private bool busy,closed;
    internal sealed record Snapshot(bool Ok,bool Configured,string Provider,string Model,string Destination,
        bool VisionSupported,bool AudioSupported,string AudioModel,long ConfigurationRevision,string Protocol,string InferenceUrl,string AudioUrl);
    private Snapshot CurrentSnapshot()
    {
        var a=current.Adapter;
        return new(true,a.Configured,a.Provider,a.Model,a.Destination,a.VisionSupported,a.AudioSupported,a.AudioModel,revision,a.Protocol,a.InferenceUrl,a.AudioUrl);
    }
    internal Snapshot Status() { lock(gate){ObjectDisposedException.ThrowIf(closed,this);return CurrentSnapshot();} }
    private void Match(long? expected,bool allowImmutableStartup)
    {
        ObjectDisposedException.ThrowIf(closed,this);
        if(revision!=expected && !(expected is null && allowImmutableStartup && revision==1))
            throw new AiAssistant.Problem(409,"模型连接已变化或预览版本无效。请刷新状态并重新确认。");
    }
    internal Snapshot Configure(long? expected,string address,string model,string audio,string key,HttpMessageHandler? testTransport=null,string protocol=AiAssistant.ChatProtocol)
        =>Replace(expected,()=>AiAssistant.FromLocalSettings(address,model,audio,key,testTransport,protocol));
    internal Snapshot Disconnect(long? expected)=>Replace(expected,AiAssistant.Offline);
    private Snapshot Replace(long? expected,Func<AiAssistant> create)
    {
        Entry retired; Snapshot result;
        lock(gate){
            Match(expected,false);
            // Keep the revision exactly representable in every browser.
            if(revision>=9_007_199_254_740_991L)throw new AiAssistant.Problem(409,"请重新启动本机助手。");
            var replacement=new Entry(create()); // validation failure leaves the active adapter untouched
            retired=current; current=replacement; ++revision; result=CurrentSnapshot();
        }
        try{retired.Adapter.Stop();}finally{Release(retired);}
        return result;
    }
    internal sealed class Lease(AiProviderSession owner,Entry entry,AiAssistant.Operation operation):IDisposable
    {
        private AiProviderSession? held=owner;
        internal AiAssistant Adapter=>entry.Adapter;
        internal CancellationToken Token=>operation.Token;
        public void Dispose()
        {
            var acquired=Interlocked.Exchange(ref held,null);
            if(acquired==null)return;
            try{operation.Dispose();}finally{lock(acquired.gate)acquired.busy=false;acquired.Release(entry);}
        }
    }
    internal Lease Begin(long? expected,CancellationToken ct)
    {
        lock(gate){
            Match(expected,true);
            if(busy)throw new AiAssistant.Problem(429,"已有一个 AI 请求进行中，请等它结束再发送。");
            var op=current.Adapter.Begin(ct);busy=true;++current.References;
            return new(this,current,op);
        }
    }
    private void Release(Entry e)
    {
        bool dispose;lock(gate){dispose=--e.References==0;}
        if(dispose)e.Adapter.Dispose();
    }
    internal void Stop()
    {
        Entry e;lock(gate){if(closed)return;e=current;++e.References;}
        try{e.Adapter.Stop();}finally{Release(e);}
    }
    public void Dispose()
    {
        Entry e;lock(gate){if(closed)return;closed=true;e=current;current=new(AiAssistant.Offline());}
        try{e.Adapter.Stop();}finally{Release(e);}
    }
}
