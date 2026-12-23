namespace SkyPilot.Daily.Browser;

/// <summary>Explicitly started, local, read-only synthetic fixture. Not browser/desktop control.</summary>
public sealed class BrowserSessions : IDisposable
{
    private readonly object sync = new();
    private PracticeSession? session;
    private bool closed;
    public const string PracticeOrigin = PracticeProtocol.Origin;

    public (string Url,string Pair) Start(bool alternate)
    {
        lock(sync)
        {
            ObjectDisposedException.ThrowIf(closed,this);
            Reset();
            // No installation, browser launch, default-profile access, port fallback or network discovery.
            var next=new PracticeSession(alternate);
            session=next;
            return (PracticeProtocol.Address,next.Pair);
        }
    }

    public string? Poll()
    {
        lock(sync)
        {
            if(session is not {Live:true}){Reset();return null;}
            return session.TakeTransfer();
        }
    }

    // Optional fallback for the consumer's explicit paste/submit, sharing the same once-per-round gate.
    public bool TryManualReceipt(string? text,out string? summary)
    {
        lock(sync)
        {
            summary=null;
            if(text is null||session is not {Live:true} active||!active.Consume(text,out var value))return false;
            summary=value;return true;
        }
    }

    public void Stop(){lock(sync)Reset();}
    public void Dispose(){lock(sync){if(closed)return;closed=true;Reset();}}
    private void Reset(){var previous=session;session=null;previous?.Dispose();}
}
