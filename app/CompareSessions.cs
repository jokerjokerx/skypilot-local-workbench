using System.Collections.Immutable;
using SkyPilot.Daily.Compare;
using SkyPilot.Daily.Office;

internal sealed class CompareSessions : IDisposable
{
    internal const int PageSize=30, LinesPerSide=12;
    internal enum Side { Before, After }
    internal sealed record Slot(string FileName,WorkbookIndex Index);
    internal sealed record Uploaded(string FileName);
    internal sealed class View(string id,InventoryComparison result)
    {
        internal string Id {get;}=id;
        internal InventoryComparison Result {get;}=result;
        // Only materialize after an explicit differences-page request. Keep references
        // by ordinal in the immutable snapshot: no re-read, reclassification or re-sort.
        private readonly Lazy<ImmutableArray<int>> differences=new(()=>Enumerable.Range(0,result.Items.Length)
            .Where(i=>result.Items[i].Outcome!=Outcome.Unchanged).ToImmutableArray());
        internal int VisibleCount(bool filtered)=>filtered?differences.Value.Length:Result.Items.Length;
        internal ComparisonItem At(int position,bool filtered)=>Result.Items[filtered?differences.Value[position]:position];
    }
    internal sealed class Round
    {
        internal string Id {get;}=Guid.NewGuid().ToString("N");
        internal CancellationTokenSource Cancel {get;}=new();
        internal Slot? Before,After;
        internal View? Result;
    }
    internal sealed class Lease(Round round,CancellationTokenSource cancel):IDisposable
    {
        internal Round Round {get;}=round;
        internal CancellationToken Token {get;}=cancel.Token;
        public void Dispose()=>cancel.Dispose();
    }
    private readonly object sync=new();
    private string? directory;
    private InventoryWorkbook? office;
    private Round? active;
    private bool disposed;
    internal InventoryWorkbook Office
    {
        get {lock(sync)return office??throw new InvalidOperationException("comparison scope not created");}
    }
    internal SemaphoreSlim Gate {get;}=new(1,1);

    // The optional comparison makes no directory at app startup. First init is a
    // same-origin operator request to start reading two explicitly chosen books.
    private void EnsureRoot()
    {
        if(office is not null)return;
        if(!OperatingSystem.IsLinux())throw new PlatformNotSupportedException("仅支持本机 Linux 对比。");
        string path=Directory.CreateTempSubdirectory("skypilot-daily-compare-").FullName;
        try {
            if(File.GetUnixFileMode(path)!=(UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute))
                throw new IOException("unsafe comparison staging mode");
            office=new InventoryWorkbook(path);directory=path;
        } catch {
            Directory.Delete(path,false);throw;
        }
    }

    internal string? Begin()
    {
        Round? prior;
        Round next;
        lock(sync){
            if(disposed)return null;
            EnsureRoot();
            prior=active;next=new();active=next;
        }
        Release(prior);
        return next.Id;
    }

    internal Lease? TryLease(string id,CancellationToken ct)
    {
        lock(sync){
            if(disposed||active is not { } round||round.Id!=id)return null;
            var stop=CancellationTokenSource.CreateLinkedTokenSource(round.Cancel.Token,ct);
            stop.CancelAfter(TimeSpan.FromSeconds(35));
            return new(round,stop);
        }
    }

    private bool Matches(Lease lease)=>!disposed&&ReferenceEquals(active,lease.Round)&&!lease.Token.IsCancellationRequested;
    internal Uploaded? NewUpload(Lease lease,Side side)
    {
        lock(sync){
            if(!Matches(lease))return null;
            var r=lease.Round;
            if((side==Side.Before && (r.Before is not null||r.After is not null))||
               (side==Side.After && (r.Before is null||r.After is not null)))return null;
            return new(Guid.NewGuid().ToString("N")+".xlsx");
        }
    }

    internal FileStream CreateUpload(Uploaded pending)
    {
        if(!OperatingSystem.IsLinux())throw new PlatformNotSupportedException("仅支持本机 Linux 对比。");
        return new FileStream(Absolute(pending.FileName),new FileStreamOptions{
            Mode=FileMode.CreateNew,Access=FileAccess.Write,Share=FileShare.None,Options=FileOptions.Asynchronous,
            UnixCreateMode=UnixFileMode.UserRead|UnixFileMode.UserWrite
        });
    }

    internal bool Store(Lease lease,Side side,Uploaded pending,WorkbookIndex index)
    {
        lock(sync){
            if(!Matches(lease))return false;
            var round=lease.Round;
            if(side==Side.Before){
                if(round.Before is not null||round.After is not null)return false;
                round.Before=new(pending.FileName,index);
            } else {
                if(round.Before is null||round.After is not null)return false;
                round.After=new(pending.FileName,index);
            }
            return true;
        }
    }

    internal (Slot Before,Slot After)? Slots(Lease lease)
    {
        lock(sync){
            if(!Matches(lease)||lease.Round.Before is not { } before||lease.Round.After is not { } after)return null;
            lease.Round.Result=null;
            return (before,after);
        }
    }

    internal View? Install(Lease lease,InventoryComparison data)
    {
        lock(sync){
            if(!Matches(lease))return null;
            var view=new View(Guid.NewGuid().ToString("N"),data);
            lease.Round.Result=view;return view;
        }
    }

    internal View? GetView(Lease lease,string viewId)
    {
        lock(sync){
            return Matches(lease)&&lease.Round.Result is {} v&&v.Id==viewId?v:null;
        }
    }

    private string Absolute(string f)
    {
        if(f.Length!=37||!f.EndsWith(".xlsx",StringComparison.Ordinal)||!f.Take(32).All(char.IsAsciiHexDigit))
            throw new ArgumentException("invalid private compare slot");
        return Path.Combine(directory??throw new InvalidOperationException("comparison scope not created"),f);
    }

    internal void Delete(string filename)
    {
        try{File.Delete(Absolute(filename));}
        catch(IOException){}catch(UnauthorizedAccessException){}
    }

    internal bool Clear(string id)=>Invalidate(id,false);
    internal void Stop()=>Invalidate(null,false);

    private bool Invalidate(string? only,bool close)
    {
        Round? previous;
        lock(sync){
            if(disposed||(only is not null&&active?.Id!=only))return false;
            if(close)disposed=true;
            previous=active;active=null;
        }
        Release(previous);
        return true;
    }

    private void Release(Round? prior)
    {
        if(prior is null)return;
        try{prior.Cancel.Cancel();}
        finally {
            prior.Cancel.Dispose();
            if(prior.Before is { } left)Delete(left.FileName);
            if(prior.After is { } right)Delete(right.FileName);
            prior.Before=null;prior.After=null;prior.Result=null;
        }
    }

    public void Dispose()
    {
        Invalidate(null,true);
        // Remove only the private root if empty. In-flight uploads own their exact filename in finally.
        if(directory is { } path)try{Directory.Delete(path,false);}catch(IOException){}catch(UnauthorizedAccessException){}
        Gate.Dispose();
    }
}
