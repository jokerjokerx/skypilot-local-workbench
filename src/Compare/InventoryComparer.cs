using System.Collections.Immutable;
using System.Globalization;
using System.Numerics;
using System.Text.Json.Serialization;
using SkyPilot.Daily.Office;
using SkyPilot.OfficeLocal;

namespace SkyPilot.Daily.Compare;

[JsonConverter(typeof(JsonStringEnumConverter<Presence>))]
public enum Presence { Both, Added, Removed }
[JsonConverter(typeof(JsonStringEnumConverter<Outcome>))]
public enum Outcome { Unchanged, Changed, Added, Removed, NeedsReview }
[JsonConverter(typeof(JsonStringEnumConverter<ReviewReason>))]
public enum ReviewReason { DuplicateBefore, DuplicateAfter, UnknownBefore, UnknownAfter }

public sealed record InventoryKey(string Warehouse,string Product,string Unit);
public sealed record SourceLine(int SourceRow,string? ExactQuantity,
    [property:JsonConverter(typeof(JsonStringEnumConverter<QuantityState>))]QuantityState QuantityState,string Note);
public sealed record ComparisonItem(InventoryKey Key,Presence Presence,Outcome Outcome,
    ImmutableArray<SourceLine> Before,ImmutableArray<SourceLine> After,string? ExactDelta,ImmutableArray<ReviewReason> Reasons);
public sealed record ComparisonScope(string SheetName,string Warehouse,string SourceSha256,int RowCount,int HiddenRows,
    ImmutableArray<string> Warnings);
public sealed record ComparisonCounts(int Keys,int Unchanged,int Changed,int Added,int Removed,int NeedsReview,
    int StructurallyAdded,int StructurallyRemoved);
public sealed record InventoryComparison(ComparisonScope Before,ComparisonScope After,ComparisonCounts Counts,
    ImmutableArray<ComparisonItem> Items);

/// <summary>
/// Pure comparison of exact selected workbook scopes; no reads, writes, side effects,
/// aggregations, deduplication, stock-truth claims or automatic alias/unit conversion.
/// </summary>
public static class InventoryComparer
{
    public const int MaxRowsPerPreview=12_000;
    public const int MaxKeys=2*MaxRowsPerPreview;

    public static InventoryComparison Compare(InventoryPreview before,InventoryPreview after,CancellationToken ct=default)
    {
        ArgumentNullException.ThrowIfNull(before);ArgumentNullException.ThrowIfNull(after);ct.ThrowIfCancellationRequested();
        if(!StringComparer.Ordinal.Equals(before.Warehouse,after.Warehouse))
            throw new ArgumentException("两份预览的仓库范围须完全相同（同一仓库，或两边都不筛选）。");
        var items=CompareRows(before.Rows,after.Rows,ct);
        var counts=new ComparisonCounts(items.Length,
            items.Count(r=>r.Outcome==Outcome.Unchanged),items.Count(r=>r.Outcome==Outcome.Changed),
            items.Count(r=>r.Outcome==Outcome.Added),items.Count(r=>r.Outcome==Outcome.Removed),
            items.Count(r=>r.Outcome==Outcome.NeedsReview),items.Count(r=>r.Presence==Presence.Added),items.Count(r=>r.Presence==Presence.Removed));
        ct.ThrowIfCancellationRequested();
        return new(Scope(before),Scope(after),counts,items);
    }

    internal static ImmutableArray<ComparisonItem> CompareRows(
        ImmutableArray<WorkbookRow> before,ImmutableArray<WorkbookRow> after,CancellationToken ct=default)
    {
        ct.ThrowIfCancellationRequested();
        if(before.IsDefault||after.IsDefault)throw new ArgumentException("两份清单须来自已完成验证的预览。");
        if(before.Length>MaxRowsPerPreview||after.Length>MaxRowsPerPreview)
            throw new ArgumentException("每份已验证预览最多 12,000 行。不会截断后比较。");
        var groups=new Dictionary<InventoryKey,Group>();
        void Add(ImmutableArray<WorkbookRow> list,bool old)
        {
            foreach(var row in list){
                ct.ThrowIfCancellationRequested();
                var key=new InventoryKey(row.Warehouse,row.Product,row.Unit);
                if(!groups.TryGetValue(key,out var group)){
                    group=new Group(); groups.Add(key,group);
                }
                (old?group.Before:group.After).Add(row);
            }
        }
        Add(before,true);Add(after,false);
        var ordered=groups.Keys.ToArray();
        Array.Sort(ordered,KeyOrder.Instance);
        var items=ImmutableArray.CreateBuilder<ComparisonItem>(groups.Count);
        foreach(var key in ordered){
            ct.ThrowIfCancellationRequested();
            var group=groups[key];
            var left=group.Before; var right=group.After;
            var presence=left.Count==0?Presence.Added:right.Count==0?Presence.Removed:Presence.Both;
            var reasons=ImmutableArray.CreateBuilder<ReviewReason>(4);
            if(left.Count>1)reasons.Add(ReviewReason.DuplicateBefore);
            if(right.Count>1)reasons.Add(ReviewReason.DuplicateAfter);
            if(left.Any(r=>!Known(r)))reasons.Add(ReviewReason.UnknownBefore);
            if(right.Any(r=>!Known(r)))reasons.Add(ReviewReason.UnknownAfter);

            Outcome result;
            string? delta=null;
            if(reasons.Count>0)result=Outcome.NeedsReview;
            else if(presence==Presence.Added)result=Outcome.Added;
            else if(presence==Presence.Removed)result=Outcome.Removed;
            else {
                var old=left[0].Quantity!.Value;
                var current=right[0].Quantity!.Value;
                result=current==old?Outcome.Unchanged:Outcome.Changed;
                delta=Difference(old,current);
            }
            items.Add(new(key,presence,result,Lines(left,ct),Lines(right,ct),delta,reasons.ToImmutable()));
        }
        ct.ThrowIfCancellationRequested();
        return items.MoveToImmutable();
    }

    private static bool Known(WorkbookRow row)=>row.State==QuantityState.Known&&row.Quantity.HasValue;
    private static ComparisonScope Scope(InventoryPreview p)
        =>new(p.SheetName,p.Warehouse,p.SourceSha256,p.Rows.Length,p.HiddenRows,p.Warnings);

    private static ImmutableArray<SourceLine> Lines(List<WorkbookRow> rows,CancellationToken ct)
    {
        var result=ImmutableArray.CreateBuilder<SourceLine>(rows.Count);
        foreach(var r in rows.OrderBy(x=>x.SourceRow).ThenBy(x=>x.State).ThenBy(x=>x.Quantity)){
            ct.ThrowIfCancellationRequested();
            result.Add(new(r.SourceRow,Known(r)?Canonical(r.Quantity!.Value):null,r.State,r.Note));
        }
        return result.MoveToImmutable();
    }
    private static string Difference(decimal before,decimal after)
    {
        var (beforeCoefficient,beforeScale)=Decompose(before);var (afterCoefficient,afterScale)=Decompose(after);
        int scale=Math.Max(beforeScale,afterScale);
        var exact=(afterCoefficient*BigInteger.Pow(10,scale-afterScale))-
            (beforeCoefficient*BigInteger.Pow(10,scale-beforeScale));
        return Format(exact,scale);
    }
    private static string Canonical(decimal n)
    {
        var (coefficient,scale)=Decompose(n);return Format(coefficient,scale);
    }
    private static (BigInteger Coefficient,int Scale) Decompose(decimal n)
    {
        Span<int> b=stackalloc int[4];
        decimal.GetBits(n,b);
        BigInteger bits=(uint)b[0]|((BigInteger)(uint)b[1]<<32)|((BigInteger)(uint)b[2]<<64);
        return (b[3]<0?-bits:bits,(b[3]>>16)&255);
    }
    private static string Format(BigInteger coefficient,int scale)
    {
        if(coefficient.IsZero)return "0";
        string sign=coefficient.Sign<0?"-":"";
        string digits=BigInteger.Abs(coefficient).ToString(CultureInfo.InvariantCulture);
        if(scale==0)return sign+digits;
        if(digits.Length<=scale)digits=digits.PadLeft(scale+1,'0');
        return sign+digits.Insert(digits.Length-scale,".").TrimEnd('0').TrimEnd('.');
    }
    private sealed class Group
    {
        internal List<WorkbookRow> Before{get;}=[];
        internal List<WorkbookRow> After{get;}=[];
    }
    private sealed class KeyOrder : IComparer<InventoryKey>
    {
        internal static KeyOrder Instance{get;}=new();
        public int Compare(InventoryKey? a,InventoryKey? b)
        {
            if(a is null||b is null)return a is null?(b is null?0:-1):1;
            int c=StringComparer.Ordinal.Compare(a.Warehouse,b.Warehouse);
            if(c!=0)return c;
            c=StringComparer.Ordinal.Compare(a.Product,b.Product);
            return c==0?StringComparer.Ordinal.Compare(a.Unit,b.Unit):c;
        }
    }
}
