using SkyPilot.Daily.Office;

internal sealed class DailyState : IDisposable
{
    private readonly object gate=new();
    private CancellationTokenSource epoch=new();
    private long rev;
    private bool disposed;
    private Book? book;
    private View? view;
    public string Root {get;}

    public DailyState()
    {
        if(!OperatingSystem.IsLinux())throw new PlatformNotSupportedException();
        var d=Directory.CreateTempSubdirectory("skypilot-daily-");
        Root=d.FullName;
        var mode=File.GetUnixFileMode(Root);
        if(mode!=(UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute))
            throw new IOException("unsafe temp mode");
    }

    internal sealed record Item(string Id,string FileName);
    internal sealed record Book(Item Item,string SourceHash,string DisplayName)
    {
        public string FileName=>Item.FileName;
    }
    internal sealed record View(string Id,Book Book,InventoryPreview Preview);
    internal sealed class Lease(long revision,CancellationTokenSource source):IDisposable
    {
        public long Revision {get;}=revision;
        public CancellationToken Token {get;}=source.Token;
        public void Dispose()=>source.Dispose();
    }
    public Lease Begin(CancellationToken ct)
    {
        lock(gate){
            ObjectDisposedException.ThrowIf(disposed,this);
            return new(rev,CancellationTokenSource.CreateLinkedTokenSource(epoch.Token,ct));
        }
    }
    private bool Matches(Lease a)=>!disposed&&a.Revision==rev&&!a.Token.IsCancellationRequested;
    public bool IsCurrent(Lease a){lock(gate)return Matches(a);}
    public Item NewBookFile(Lease lease)
    {
        string? previous;
        lock(gate){
            if(!Matches(lease))throw new OperationCanceledException();
            previous=book?.FileName;book=null;view=null;
        }
        if(previous is not null)Remove(previous);
        string nonce=Guid.NewGuid().ToString("N");return new(nonce,nonce+".xlsx");
    }
    public string Absolute(string name)
    {
        if(name.Length!=37||!name.EndsWith(".xlsx",StringComparison.Ordinal)||
            !name.AsSpan(0,32).ToArray().All(char.IsAsciiHexDigit))throw new ArgumentException("invalid staging key");
        return Path.Combine(Root,name);
    }
    public bool Install(Lease a,Item item,string hash,string name)
    {
        lock(gate){if(!Matches(a)||book is not null)return false;book=new(item,hash,name);return true;}
    }
    public Book? GetBook(Lease a,string id)
    {
        lock(gate)return Matches(a)&&book?.Item.Id==id?book:null;
    }
    public void ClearView(Lease a){lock(gate)if(Matches(a))view=null;}
    public string? InstallView(Lease a,Book expected,InventoryPreview preview)
    {
        lock(gate){
            if(!Matches(a)||!ReferenceEquals(expected,book))return null;
            view=new(Guid.NewGuid().ToString("N"),expected,preview);return view.Id;
        }
    }
    public void RevokeView(string bookId,string viewId)
    {
        lock(gate)if(!disposed&&view is { } candidate&&candidate.Id==viewId&&candidate.Book.Item.Id==bookId)
            view=null;
    }
    public View? TakeView(Lease a,string bookId,string viewId)
    {
        lock(gate){
            if(!Matches(a)||view is not { } active||active.Id!=viewId||active.Book.Item.Id!=bookId||!ReferenceEquals(book,active.Book))return null;
            view=null;return active;
        }
    }
    public void Remove(string name){try{File.Delete(Absolute(name));}catch(IOException){}catch(UnauthorizedAccessException){}}
    public void Stop()=>Invalidate(false);
    private void Invalidate(bool close)
    {
        CancellationTokenSource old;
        string? prior;
        lock(gate){
            if(disposed)return;
            disposed=close;
            old=epoch;
            if(!close)epoch=new();
            rev++;
            prior=book?.FileName;book=null;view=null;
        }
        try{old.Cancel();}
        finally{
            old.Dispose();
            if(prior is not null)Remove(prior);
        }
    }
    public void Dispose()
    {
        Invalidate(true);
        try{Directory.Delete(Root,false);}
        catch(IOException){}catch(UnauthorizedAccessException){}
    }
}
