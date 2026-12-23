using System.Text.Json;
using SkyPilot.Daily.Compare;
using SkyPilot.Daily.Office;

internal static class CompareRoutes
{
    private const string Xlsx="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

    internal static void Install(WebApplication app,CompareSessions state,
        Func<HttpContext,CancellationToken,string[],Task<Dictionary<string,JsonElement>?>> readFields,
        Func<Dictionary<string,JsonElement>?,string,int,string?> field,
        Func<string,int,IResult> error)
    {
        void Post(string route,Func<HttpContext,Task<IResult>> handler)=>app.MapPost("/api/compare/"+route,(Delegate)handler);
        bool Id(string? s)=>s is {Length:32}&&s.All(char.IsAsciiHexDigit);

        async Task<IResult> Guard(HttpContext c,string? round,Func<CompareSessions.Lease,Task<IResult>> work)
        {
            if(!Id(round))return error("对比轮次无效，请重新读取两份文件。",409);
            if(!await state.Gate.WaitAsync(0,c.RequestAborted))return error("另一项对比操作正在进行。",409);
            try {
                using var l=state.TryLease(round!,c.RequestAborted);
                return l is null?error("对比轮次已撤销，请重新选择。",409):await work(l);
            } catch(OperationCanceledException) {return error("对比已取消，没有发布结果。",409);}
            catch(InvalidDataException ex) when(ex.Message is "在指定可见工作表中未找到该仓库的精确名称。")
            {return error("两份工作表都需要含这个精确仓库名，或留空比较全部仓库。",422);}
            catch(Exception e) when(e is IOException or InvalidDataException or UnauthorizedAccessException or
                FormatException or ArgumentException or InvalidOperationException or System.Xml.XmlException or
                DocumentFormat.OpenXml.Packaging.OpenXmlPackageException)
            {return error("对比文件未通过本机库存格式检查，请检查无宏工作簿和表头。",422);}
            finally {state.Gate.Release();}
        }

        Post("begin",async c=>{
            if((await readFields(c,c.RequestAborted,[]))?.Count!=0)return error("对比只能从本机页面开始。",400);
            c.RequestAborted.ThrowIfCancellationRequested();
            try{return state.Begin() is { } id?Results.Json(new{ok=true,roundId=id}):error("本机服务正在停止。",409);}
            catch(Exception ex) when(ex is IOException or UnauthorizedAccessException or PlatformNotSupportedException)
            {return error("本机对比暂存目录无法安全使用。单份工作簿仍可单独使用。",422);}
        });

        async Task<IResult> Upload(HttpContext c,CompareSessions.Side side)
        {
            var h=c.Request.Headers["X-SkyPilot-Compare-Round"];
            string? id=h.Count==1?h[0]:null;
            return await Guard(c,id,async lease=>{
                var pending=state.NewUpload(lease,side);
                if(pending is null)return error("对比文件不属于本轮顺序。请重新选择两份文件。",409);
                bool kept=false,created=false;
                try{
                    string media=(c.Request.ContentType??"").Split(';',2)[0];
                    if(media!=Xlsx&&media!="application/octet-stream")return error("只接受非空的 .xlsx 文件。",415);
                    if(c.Request.ContentLength==0||c.Request.ContentLength>InventoryWorkbook.MaxUploadBytes)
                        return error("每份文件不能超过 16 MiB，且不能是空文件。",413);
                    int total=0;
                    using(var f=state.CreateUpload(pending)){
                        created=true;
                        var buffer=new byte[64*1024];
                        try{
                            for(;;){
                                int n=await c.Request.Body.ReadAsync(buffer,lease.Token);
                                if(n==0)break;
                                total+=n;
                                if(total>InventoryWorkbook.MaxUploadBytes)return error("每份文件不能超过 16 MiB。",413);
                                await f.WriteAsync(buffer.AsMemory(0,n),lease.Token);
                            }
                        } finally {Array.Clear(buffer);}
                    }
                    if(total==0)return error("文件为空。",413);
                    var index=await Task.Run(()=>state.Office.Identify(pending.FileName,lease.Token),lease.Token);
                    lease.Token.ThrowIfCancellationRequested();
                    if(!state.Store(lease,side,pending,index))return error("对比范围已经作废。",409);
                    kept=true;
                    return Results.Json(new {ok=true,sheets=index.Sheets.Select(s=>s.Name)});
                } finally{
                    if(!kept){if(created)state.Delete(pending.FileName);state.Clear(id!);}
                }
            });
        }
        Post("import-before",c=>Upload(c,CompareSessions.Side.Before));
        Post("import-after",c=>Upload(c,CompareSessions.Side.After));

        Post("run",async c=>{
            var f=await readFields(c,c.RequestAborted,["roundId","sheetBefore","sheetAfter","warehouse"]);
            var round=field(f,"roundId",32);var leftSheet=field(f,"sheetBefore",31);var rightSheet=field(f,"sheetAfter",31);
            var warehouse=field(f,"warehouse",180);
            if(f?.Count!=4||string.IsNullOrEmpty(leftSheet)||string.IsNullOrEmpty(rightSheet)||warehouse is null)
                return error("请选定两张确切的工作表；仓库留空或填写同一个全名。",400);
            return await Guard(c,round,async lease=>{
                var slots=state.Slots(lease);
                if(slots is not { } pair)return error("两份文件尚未在本轮完成读取。",409);
                if(!pair.Before.Index.Sheets.Any(s=>s.Name==leftSheet)||!pair.After.Index.Sheets.Any(s=>s.Name==rightSheet))
                    return error("所选工作表不属于本轮两份文件。",400);
                var data=await Task.Run(()=>{
                    var left=state.Office.Preview(pair.Before.FileName,pair.Before.Index.SourceSha256,leftSheet,warehouse,lease.Token);
                    var right=state.Office.Preview(pair.After.FileName,pair.After.Index.SourceSha256,rightSheet,warehouse,lease.Token);
                    return InventoryComparer.Compare(left,right,lease.Token);
                },lease.Token);
                lease.Token.ThrowIfCancellationRequested();
                if(state.Install(lease,data) is not { } view)return error("比较已作废。",409);
                return ResultPage(view,0);
            });
        });
        Post("page",async c=>{
            var f=await readFields(c,c.RequestAborted,["roundId","viewId","page","mode"]);
            var round=field(f,"roundId",32);var viewId=field(f,"viewId",32);
            string? mode="all";
            if(f is not null&&f.TryGetValue("mode",out var chosen))
                mode=chosen.ValueKind==JsonValueKind.String?chosen.GetString():null;
            if(f is null||f.Count!=(f.ContainsKey("mode")?4:3)||mode is not ("all" or "differences")||
               !Id(viewId)||!f.TryGetValue("page",out var js)||js.ValueKind!=JsonValueKind.Number||
               !js.TryGetInt32(out var page)||page<0||page>InventoryComparer.MaxKeys/CompareSessions.PageSize)
                return error("分页请求无效。",400);
            return await Guard(c,round,lease=>{
                var view=state.GetView(lease,viewId!);
                var result=view is null?error("结果已经失效。",409)
                    :page>=Pages(view.VisibleCount(mode=="differences"))?error("没有这页结果。",400):ResultPage(view,page,mode=="differences");
                return Task.FromResult(result);
            });
        });
        Post("clear",async c=>{
            var f=await readFields(c,c.RequestAborted,["roundId"]);
            var round=field(f,"roundId",32);
            if(f?.Count!=1||!Id(round))return error("清空请求不属于本机对比轮次。",400);
            // Stale cleanup is harmless; can never cancel another active round.
            state.Clear(round!);return Results.Json(new{ok=true});
        });
    }

    private static int Pages(int items)=>Math.Max(1,(items+CompareSessions.PageSize-1)/CompareSessions.PageSize);
    private static IResult ResultPage(CompareSessions.View view,int page,bool filtered=false)
    {
        var result=view.Result;
        static object Scope(ComparisonScope x)=>new {x.SheetName,x.Warehouse,x.RowCount,x.HiddenRows,x.Warnings};
        int visible=view.VisibleCount(filtered),start=page*CompareSessions.PageSize;
        var rows=Enumerable.Range(start,Math.Min(CompareSessions.PageSize,visible-start)).Select(i=>view.At(i,filtered));
        return Results.Json(new{ok=true,viewId=view.Id,page,pages=Pages(visible),mode=filtered?"differences":"all",
            totalItems=result.Items.Length,visibleItems=visible,
            before=Scope(result.Before),after=Scope(result.After),counts=result.Counts,
            sameBytes=result.Before.SourceSha256==result.After.SourceSha256,
            items=rows.Select(r=>new {
                r.Key,r.Presence,r.Outcome,r.ExactDelta,r.Reasons,beforeCount=r.Before.Length,afterCount=r.After.Length,
                before=r.Before.Take(CompareSessions.LinesPerSide),after=r.After.Take(CompareSessions.LinesPerSide)
            })});
    }
}
