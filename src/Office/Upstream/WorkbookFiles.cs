using System.Collections.Immutable;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;

namespace SkyPilot.OfficeLocal;

public enum QuantityState { Known, Missing, FormulaUnknown, InvalidValue, UnsupportedStyle }
public sealed record WorkbookRow(int SourceRow,string Warehouse,string Product,string Unit,decimal? Quantity,QuantityState State) {
    public bool Negative => Quantity<0;
    public string? ExactQuantity=>Quantity?.ToString(CultureInfo.InvariantCulture);
    public string Note=>State switch { QuantityState.Missing=>"数量缺失", QuantityState.FormulaUnknown=>"公式未计算（缓存未采信）",
        QuantityState.InvalidValue=>"无法确定数量",QuantityState.UnsupportedStyle=>"日期或不支持的数量格式",_=>Negative?"负库存":"" };
}
public sealed record UnitBalance(string Unit,decimal SumOfKnown,int KnownRows,int UnknownRows) {
    public string ExactSumOfKnown=>SumOfKnown.ToString(CultureInfo.InvariantCulture);
}
public sealed class WorkbookPreview {
    internal WorkbookPreview(string path,string sha,string sheet,string warehouse,ImmutableArray<WorkbookRow> rows,ImmutableArray<string> warnings,int hiddenRows=0){
        SourcePath=path;SourceSha256=sha;SheetName=sheet;Warehouse=warehouse;Rows=rows;Warnings=warnings;HiddenRows=hiddenRows;
        UnitBalances=rows.GroupBy(x=>x.Unit,StringComparer.Ordinal).OrderBy(g=>g.Key,StringComparer.Ordinal)
            .Select(g=>new UnitBalance(g.Key,g.Sum(x=>x.Quantity??0m),g.Count(x=>x.Quantity.HasValue),g.Count(x=>!x.Quantity.HasValue))).ToImmutableArray();
    }
    public string SourcePath{get;} public string SourceSha256{get;} public string SheetName{get;} public string Warehouse{get;}
    public int HiddenRows{get;} public ImmutableArray<WorkbookRow> Rows{get;} public ImmutableArray<UnitBalance> UnitBalances{get;} public ImmutableArray<string> Warnings{get;}
}

internal static partial class WorkbookFiles {
    static readonly string[] Header=["仓库","商品","单位","数量"];
    const int MaxSheets=12, MaxRows=12000, MaxColumns=256, MaxCells=96000;
    static readonly Regex Reference=new(@"\A([A-Z]{1,3})([1-9][0-9]{0,6})\z",RegexOptions.CultureInvariant|RegexOptions.NonBacktracking);
    static readonly Regex Number=new(@"\A[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-6])?\z",RegexOptions.CultureInvariant|RegexOptions.NonBacktracking);
    internal static OpenSettings Settings=>new(){AutoSave=false,MaxCharactersInPart=8*1024*1024};
    /// <summary>Call only from a trusted local file chooser. Empty warehouse = all; otherwise exact match, never aliases.</summary>
    public static WorkbookPreview Preview(string sourceXlsx,string warehouse,CancellationToken ct=default)
        =>Read(sourceXlsx,warehouse,null,ct);
    public static WorkbookPreview PreviewSheet(string sourceXlsx,string sheet,string warehouse,CancellationToken ct=default)
        =>Read(sourceXlsx,warehouse,Token(sheet),ct);
    static string Token(string s){
        if(string.IsNullOrWhiteSpace(s)||s.Length>180||s.Any(c=>char.IsControl(c)||c is >= '\u202A' and <= '\u202E' or >= '\u2066' and <= '\u2069'))
            throw new InvalidDataException("库存标识缺失、过长或含方向/控制字符。");
        return s;
    }
    static string Str(OpenXmlCompositeElement node)=>string.Concat(node.ChildElements.Select(x=> x switch {
        Text t=>t.Text,Run r=>string.Concat(r.Elements<Text>().Select(t=>t.Text)),_=>string.Empty
    }));
    static string GetText(Cell? c,string[] shared,bool strict){
        if(c==null) return "";
        if(c.CellFormula!=null) {if(strict)throw new InvalidDataException("仓库、商品、单位或表头不能为公式。");return "";}
        var type=c.DataType?.Value;
        if(type==CellValues.InlineString)return c.InlineString==null?"":Str(c.InlineString);
        var v=c.CellValue?.Text??"";
        if(type==CellValues.SharedString){
            if(!int.TryParse(v,NumberStyles.None,CultureInfo.InvariantCulture,out int i)||i<0||i>=shared.Length)
                throw new InvalidDataException("共享字符串索引错误。");
            return shared[i];
        }
        if(type==CellValues.String)return v;
        if(strict&&v.Length!=0)throw new InvalidDataException("仓库、商品、单位或表头必须为文本。");
        return v;
    }
    static bool HasData(Cell? c)=>c!=null&&(c.CellFormula!=null||c.InlineString!=null||!string.IsNullOrEmpty(c.CellValue?.Text));
    static Dictionary<int,Cell> Cells(Row row,uint expected){
        var cells=new Dictionary<int,Cell>();int prev=-1;
        foreach(var c in row.Elements<Cell>()){
            var match=Reference.Match(c.CellReference?.Value??"");
            if(!match.Success||!uint.TryParse(match.Groups[2].Value,out var r)||r!=expected)throw new InvalidDataException("缺少或非法单元格坐标。");
            int col=0;foreach(char ch in match.Groups[1].Value)col=col*26+ch-'A'+1;
            if(col>MaxColumns||col<=prev)throw new InvalidDataException("列过多、重复或顺序不明。");
            prev=col;cells.Add(col,c);
        }return cells;
    }
    static (decimal?,QuantityState) Quantity(Cell? c,string[] ss, CellFormat[] styles){
        if(c?.CellFormula!=null)return(null,QuantityState.FormulaUnknown);
        if(!HasData(c))return(null,QuantityState.Missing);
        var type=c!.DataType?.Value;
        if(type!=null && type!=CellValues.Number && type!=CellValues.SharedString && type!=CellValues.InlineString && type!=CellValues.String)
            return(null,QuantityState.InvalidValue);
        var style=c.StyleIndex?.Value??0;
        if(style>0&&style>=styles.Length)throw new InvalidDataException("样式索引超范围。");
        uint format=style<styles.Length?(styles[style].NumberFormatId?.Value??0):0;
        // Explicit numeric-only style allowlist. Dates, times, percentages, and unknown/custom formats are not inventory counts.
        if(format is not (0 or 1 or 2 or 3 or 4 or 11 or 48 or 49))return(null,QuantityState.UnsupportedStyle);
        string raw=GetText(c,ss,false).Trim();
        if(raw.Length==0)return(null,QuantityState.Missing);
        if(raw.Length>30||raw.Count(char.IsAsciiDigit)>18 || !Number.IsMatch(raw)||
          !decimal.TryParse(raw,NumberStyles.Float,CultureInfo.InvariantCulture,out decimal q) || Math.Abs(q)>1_000_000_000_000m)
            return(null,QuantityState.InvalidValue);
        return(q,QuantityState.Known);
    }
    static WorkbookPreview Read(string source,string warehouse,string? selected,CancellationToken ct)
        =>ReadValidated(source,warehouse,selected,false,ct).Single();

    // Catalog mode shares the same parser, with aggregate row/cell bounds.
    internal static ImmutableArray<WorkbookPreview> ReadCatalog(string source,CancellationToken ct)
        =>ReadValidated(source,"",null,true,ct);

    static ImmutableArray<WorkbookPreview> ReadValidated(string source,string warehouse,string? selected,bool catalog,CancellationToken ct){
        ArgumentNullException.ThrowIfNull(warehouse);
        if(warehouse!="")Token(warehouse);
        ct.ThrowIfCancellationRequested();string path=PackageBoundary.LocalPath(source,true);
        using var input=PackageBoundary.OpenRead(path);string sha=Convert.ToHexString(SHA256.HashData(input));input.Position=0;
        PackageBoundary.Check(input,ct);
        using var doc=SpreadsheetDocument.Open(input,false,Settings);
        if(doc.DocumentType!=SpreadsheetDocumentType.Workbook)throw new InvalidDataException("仅支持普通无宏工作簿。");
        var part=doc.WorkbookPart??throw new InvalidDataException("缺少工作簿。");
        var ss=part.SharedStringTablePart?.SharedStringTable?.Elements<SharedStringItem>().Select(Str).ToArray()??[];
        if(ss.Length>80000||ss.Sum(s=>(long)s.Length)>3_500_000)throw new InvalidDataException("共享字符串超出限额。");
        var styles=part.WorkbookStylesPart?.Stylesheet?.CellFormats?.Elements<CellFormat>().ToArray()??[];
        var book=part.Workbook??throw new InvalidDataException("缺少工作簿 XML。");
        var sheets=book.Sheets?.Elements<Sheet>().ToArray()??[];
        if(sheets.Length is 0 or >MaxSheets)throw new InvalidDataException("没有工作表或超过 12 张。");
        var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        var ids=new HashSet<string>(StringComparer.Ordinal);
        var sequenceIds=new HashSet<uint>();
        foreach(var sh in sheets)
            if(!names.Add(Token(sh.Name?.Value??""))||sh.Id?.Value is not {Length:>0} rid||
                !ids.Add(rid)||sh.SheetId?.Value is not >0||!sequenceIds.Add(sh.SheetId.Value))
                throw new InvalidDataException("工作表名称或身份重复、缺失，不能明确选择。");
        var globalWarnings=ImmutableArray.CreateBuilder<string>();
        var previews=ImmutableArray.CreateBuilder<WorkbookPreview>(); int visited=0,cellsTotal=0;
        if(sheets.Any(s=>s.State?.Value==SheetStateValues.Hidden||s.State?.Value==SheetStateValues.VeryHidden))
            globalWarnings.Add("隐藏工作表未纳入预览。");
        if(book.WorkbookProperties?.Date1904?.Value==true) globalWarnings.Add("工作簿使用 1904 日期系统；不会把日期换算为库存。");
        foreach(var sheet in sheets){
            ct.ThrowIfCancellationRequested();
            string name=Token(sheet.Name?.Value??"");
            if(selected!=null && name!=selected ||sheet.State?.Value==SheetStateValues.Hidden||sheet.State?.Value==SheetStateValues.VeryHidden)continue;
            if(sheet.Id?.Value is not {} id||part.GetPartById(id) is not WorksheetPart wp) throw new InvalidDataException("工作表引用不支持。");
            var ws=wp.Worksheet??throw new InvalidDataException("缺少工作表 XML。");
            var data=ws.GetFirstChild<SheetData>(); if(data==null)continue;
            var first=data.Elements<Row>().FirstOrDefault();if(first==null||first.RowIndex?.Value!=1)continue;
            var headings=Cells(first,1);var map=new Dictionary<string,int>(StringComparer.Ordinal);
            bool ambiguous=false;
            foreach(var (col,c) in headings){
                if(c.CellFormula!=null)continue;
                string value=GetText(c,ss,false);
                if(Header.Contains(value,StringComparer.Ordinal)&&!map.TryAdd(value,col))ambiguous=true;
            }
            if(!Header.All(map.ContainsKey))continue;
            if(ambiguous)throw new InvalidDataException("重复表头，不能猜测列。");
            if(!catalog && previews.Count>0)throw new InvalidDataException("多张工作表都符合库存格式，请明确选择工作表。");
            var output=ImmutableArray.CreateBuilder<WorkbookRow>();
            var warnings=globalWarnings.ToImmutable().ToBuilder();
            int hiddenRows=0;
            if(ws.Elements<MergeCells>().Any(m=>m.Elements<MergeCell>().Any()))throw new InvalidDataException("库存表有合并单元格，不能猜测归属。");
            if(ws.Elements<Columns>().SelectMany(x=>x.Elements<Column>()).Any(c=>(c.Style?.Value??0)!=0))throw new InvalidDataException("暂不支持继承整列样式的数量。");
            uint prev=1;
            foreach(var row in data.Elements<Row>().Skip(1)){
                ct.ThrowIfCancellationRequested();
                uint index=row.RowIndex?.Value??0;
                if(index<=prev||index>1_048_576 || ++visited>MaxRows)throw new InvalidDataException("行号顺序不明确或超过 12,000 行。");
                if((row.StyleIndex?.Value??0)!=0)throw new InvalidDataException("暂不支持继承整行样式的数量。");
                prev=index;var line=Cells(row,index);cellsTotal+=line.Count;
                if(cellsTotal>MaxCells)throw new InvalidDataException("单元格数量超过上限。");
                Cell? At(string col)=>line.GetValueOrDefault(map[col]);
                if(!Header.Any(h=>HasData(At(h))))continue;
                string wh=Token(GetText(At("仓库"),ss,true));
                if(warehouse!=""&&warehouse!=wh)continue;
                string product=Token(GetText(At("商品"),ss,true)),unit=Token(GetText(At("单位"),ss,true));
                if(row.Hidden?.Value==true)hiddenRows++;
                var (q,state)=Quantity(At("数量"),ss,styles);
                output.Add(new(checked((int)index),wh,product,unit,q,state));
            }
            if(hiddenRows>0)warnings.Add($"包含 {hiddenRows} 条隐藏数据行；未按屏幕可见行截断。");
            int unknown=output.Count(r=>r.State!=QuantityState.Known);
            if(unknown>0)warnings.Add($"{unknown} 条数量不确定，未按零计入。");
            previews.Add(new WorkbookPreview(path,sha,name,warehouse,output.ToImmutable(),warnings.ToImmutable(),hiddenRows));
        }
        if(previews.Count==0)throw new InvalidDataException("所选范围没有可见库存表。首行需要：仓库、商品、单位、数量。");
        ct.ThrowIfCancellationRequested();
        return previews.ToImmutable();
    }
}


