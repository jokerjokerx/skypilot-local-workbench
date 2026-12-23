using System.Collections.Immutable;
using System.Globalization;
using System.Security.Cryptography;
using System.Text.Json;
using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;
using SkyPilot.Daily.Compare;
using SkyPilot.Daily.Office;
using SkyPilot.OfficeLocal;

if(!OperatingSystem.IsLinux())return 3;
if(args.Length!=1||Directory.Exists(args[0]))throw new ArgumentException("Expected a new synthetic-only scratch directory.");
string home=Path.GetFullPath(args[0]);
Directory.CreateDirectory(home,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
string FileOf(string f)=>Path.Combine(home,f);
var office=new InventoryWorkbook(home);
const string beforeName="before.xlsx",afterName="after.xlsx",beforeTab="昨日盘点",afterTab="本次检查",store="示例 仓";

static Cell Txt(string a,string text)=>new(){CellReference=a,DataType=CellValues.InlineString,InlineString=new InlineString(new Text(text){Space=SpaceProcessingModeValues.Preserve})};
static Row Row(uint line,string wh,string product,string unit,string? value,bool formula=false,bool hidden=false) {
    var row=new Row{RowIndex=line,Hidden=hidden};
    row.Append(Txt($"A{line}",wh),Txt($"B{line}",product),Txt($"C{line}",unit));
    if(value!=null)row.Append(new Cell { CellReference=$"D{line}",DataType=CellValues.Number,
        CellValue=new CellValue(value),CellFormula=formula?new CellFormula("1+1"):null });
    return row;
}
void Make(string file,string tab,Row[] rows){
    using var output=new FileStream(FileOf(file),FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None);
    using var doc=SpreadsheetDocument.Create(output,SpreadsheetDocumentType.Workbook);
    var part=doc.AddWorkbookPart();var sheet=part.AddNewPart<WorksheetPart>();
    var h=new Row{RowIndex=1};
    h.Append(Txt("A1","仓库"),Txt("B1","商品"),Txt("C1","单位"),Txt("D1","数量"));
    var content=new SheetData(h);content.Append(rows);
    sheet.Worksheet=new Worksheet(content);sheet.Worksheet.Save();
    part.Workbook=new Workbook(new Sheets(new Sheet{Id=part.GetIdOfPart(sheet),Name=tab,SheetId=1}));
    part.Workbook.Save();
}
Make(beforeName,beforeTab,[
    Row(2,store,"同比","盒","1.000"),
    Row(3,store,"带 空格","斤","12.500"),
    Row(4,store,"带 空格","箱","7"),
    Row(5,store,"公式","盒","999.90",formula:true),
    Row(6,store,"重复","袋","3",hidden:true),
    Row(8,store,"重复","袋","5"),
    Row(9,store,"移除","盒","3"),
    Row(10,store,"移除未知","盒",null),
    Row(12,store,"极小差","盒","0.0000000000000001e-6"),
    Row(14,store,"Café","箱","13"),
    Row(15,"其它仓","对照数量","箱","6"),
    Row(17,store,"单位变动","箱","2"),
    Row(18,store,"两边重复且未知","盒","1"),
    Row(19,store,"两边重复且未知","盒",null),
]);
Make(afterName,afterTab,[
    Row(2,store,"带 空格","斤","10"),
    Row(3,store,"带 空格","箱","10"),
    Row(4,store,"公式","盒","0"),
    Row(5,store,"同比","盒","1"),
    Row(6,store,"重复","袋","8"),
    Row(7,store,"新增","袋","2"),
    Row(8,store,"新增未知","袋","333.3",formula:true),
    Row(10,store,"极小差","盒","1000000000000"),
    Row(11,store,"Cafe\u0301","箱","13"),
    Row(14,"其它仓","对照数量","箱","6"),
    Row(15,store,"单位变动","份","8"),
    Row(16,store,"两边重复且未知","盒","1"),
    Row(17,store,"两边重复且未知","盒","42",formula:true),
]);
static string Hash(string file){using var read=File.OpenRead(file);return Convert.ToHexString(SHA256.HashData(read));}
var beforeHash=Hash(FileOf(beforeName));
var afterHash=Hash(FileOf(afterName));
InventoryPreview P(string item,string tab,string warehouse="")=>office.Preview(item,office.Identify(item).SourceSha256,tab,warehouse);
var before=P(beforeName,beforeTab);var after=P(afterName,afterTab);
var cmp=InventoryComparer.Compare(before,after);
var lookup=cmp.Items.ToDictionary(r=>(r.Key.Warehouse,r.Key.Product,r.Key.Unit));
ComparisonItem K(string p,string u)=>lookup[(store,p,u)];
static WorkbookRow Typed(int row,string wh,string p,string u,decimal? n,QuantityState? state=null)
    =>new(row,wh,p,u,n,state??(n is null?QuantityState.Missing:QuantityState.Known));
int pass=0,fail=0;
void Test(string title,Action handler){try{handler();pass++;Console.WriteLine("PASS "+title);}catch(Exception ex){fail++;Console.WriteLine("FAIL "+title+": "+ex);}}
void Assert(bool match){if(!match)throw new Exception("assertion failure");}
void Deny(Action fn){
    try{fn();}
    catch(Exception e)when(e is ArgumentException or OperationCanceledException){return;}
    throw new Exception("unexpected acceptance");
}
Test("actual OpenXML inputs validated, scopes and source-row lineage preserved",()=>{
    Assert(cmp.Before is { SheetName:beforeTab, HiddenRows:1, RowCount:14 } && cmp.After is { SheetName:afterTab, RowCount:13});
    Assert(cmp.Before.SourceSha256==beforeHash&&cmp.After.SourceSha256==afterHash);
    Assert(cmp.Before.Warnings.Any(w=>w.Contains("隐藏数据行"))&&cmp.Before.Warnings.Any(w=>w.Contains("数量不确定")));
    Assert(K("带 空格","斤").Before[0].SourceRow==3&&K("带 空格","斤").After[0].SourceRow==2);
});
Test("same number with different text scale is unchanged; changes preserve exact deltas across units",()=>{
    Assert(K("同比","盒") is { Presence:Presence.Both, Outcome:Outcome.Unchanged, ExactDelta:"0" });
    Assert(K("带 空格","斤") is { Outcome:Outcome.Changed, ExactDelta:"-2.5" });
    Assert(K("带 空格","箱") is { Outcome:Outcome.Changed, ExactDelta:"3" });
    Assert(K("单位变动","箱") is {Outcome:Outcome.Removed, ExactDelta:null});
    Assert(K("单位变动","份") is {Outcome:Outcome.Added, ExactDelta:null});
});
Test("exact ordinal, never trim/case fold or normalize keys",()=>{
    Assert(K("Café","箱").Outcome==Outcome.Removed&&K("Cafe\u0301","箱").Outcome==Outcome.Added);
    var exact=InventoryComparer.CompareRows(
        [Typed(2,store,"Ab","袋",2),Typed(3,store,"有 空格","袋",3),Typed(4,store,"A","袋",4)],
        [Typed(2,store,"ab","袋",2),Typed(3,store,"有空格","袋",3),Typed(4,store," A","袋",4)]);
    Assert(exact.Length==6&&exact.All(r=>r.Presence!=Presence.Both));
});
Test("unknown formula including cached positive is not zero, retains reason and no delta",()=>{
    var r=K("公式","盒");
    Assert(r.Outcome==Outcome.NeedsReview&&r.ExactDelta is null&&r.Reasons.SequenceEqual([ReviewReason.UnknownBefore]));
    Assert(r.Before[0] is {SourceRow:5,ExactQuantity:null,QuantityState:QuantityState.FormulaUnknown});
    Assert(r.After[0] is {SourceRow:4,ExactQuantity:"0"});
});
Test("duplicates never summed or guessed; retains all lineage and reasons, includes unknown on either side",()=>{
    var found=K("重复","袋");
    Assert(found.Outcome==Outcome.NeedsReview&&found.ExactDelta is null&&found.Reasons.SequenceEqual([ReviewReason.DuplicateBefore]));
    Assert(found.Before.Select(r=>r.SourceRow).SequenceEqual([6,8])&&found.Before.Select(r=>r.ExactQuantity).SequenceEqual(["3","5"]));
    var both=K("两边重复且未知","盒");
    Assert(both.Reasons.SequenceEqual([ReviewReason.DuplicateBefore,ReviewReason.DuplicateAfter,ReviewReason.UnknownBefore,ReviewReason.UnknownAfter]));
    Assert(both.Outcome==Outcome.NeedsReview&&both.ExactDelta==null&&both.After.Select(r=>r.SourceRow).SequenceEqual([16,17]));
});
Test("additions and removals distinct, including structural presence when unknown",()=>{
    Assert(K("新增","袋") is {Presence:Presence.Added,Outcome:Outcome.Added,ExactDelta:null});
    Assert(K("移除","盒") is {Presence:Presence.Removed,Outcome:Outcome.Removed,ExactDelta:null});
    Assert(K("新增未知","袋") is {Presence:Presence.Added,Outcome:Outcome.NeedsReview,ExactDelta:null});
    Assert(K("移除未知","盒") is {Presence:Presence.Removed,Outcome:Outcome.NeedsReview,ExactDelta:null});
    var n=cmp.Counts;
    Assert(n.Keys==n.Unchanged+n.Changed+n.Added+n.Removed+n.NeedsReview&&n.StructurallyAdded>n.Added&&n.StructurallyRemoved>n.Removed);
});
Test("exact decimal coefficients certify differences beyond native decimal scale/alignment precision",()=>{
    CultureInfo.CurrentCulture=CultureInfo.GetCultureInfo("fr-FR");
    Assert(K("极小差","盒") is {Outcome:Outcome.Changed,ExactDelta:"999999999999.9999999999999999999999"});
    var extremes=InventoryComparer.CompareRows([Typed(2,store,"x","件",0.0000000000000000000000000001m)],
        [Typed(2,store,"x","件",decimal.MinValue)]).Single();
    Assert(extremes.ExactDelta=="-79228162514264337593543950335.0000000000000000000000000001");
    Assert(extremes.Before[0].ExactQuantity=="0.0000000000000000000000000001");
});
Test("deterministic sort and lineage unaffected by source list ordering",()=>{
    var normal=InventoryComparer.CompareRows(before.Rows,after.Rows);
    var reversed=InventoryComparer.CompareRows(before.Rows.Reverse().ToImmutableArray(),after.Rows.Reverse().ToImmutableArray());
    Assert(JsonSerializer.Serialize(normal)==JsonSerializer.Serialize(reversed));
    var ordinal=normal.Select(x=>x.Key).OrderBy(x=>x.Warehouse,StringComparer.Ordinal)
        .ThenBy(x=>x.Product,StringComparer.Ordinal).ThenBy(x=>x.Unit,StringComparer.Ordinal);
    Assert(normal.Select(x=>x.Key).SequenceEqual(ordinal));
});
Test("scope mismatch rejected, same exact filters accepted, no false structural changes from mismatched filters",()=>{
    var b=P(beforeName,beforeTab,store);
    var a=P(afterName,afterTab,store);
    Assert(InventoryComparer.Compare(b,a).Items.All(r=>r.Key.Warehouse==store));
    Deny(()=>InventoryComparer.Compare(before,a));
    Deny(()=>InventoryComparer.Compare(b,P(afterName,afterTab,"其它仓")));
});
Test("bounded inputs reject instead of truncating; exact upper bound and canceled operations",()=>{
    var b=Enumerable.Range(0,InventoryComparer.MaxRowsPerPreview).Select(i=>Typed(i+2,store,$"a{i}", "件",i)).ToImmutableArray();
    var a=Enumerable.Range(0,InventoryComparer.MaxRowsPerPreview).Select(i=>Typed(i+2,store,$"z{i}", "件",i)).ToImmutableArray();
    Assert(InventoryComparer.CompareRows(b,a).Length==InventoryComparer.MaxKeys);
    Deny(()=>InventoryComparer.CompareRows(b.Add(Typed(1,store,"extra","件",0)),a));
    Deny(()=>InventoryComparer.CompareRows(b,a,new CancellationToken(true)));
    Assert(InventoryComparer.CompareRows([],[]).IsEmpty);
});
Test("typed JSON output does not include staging paths and re-comparison leaves both files unchanged",()=>{
    var options=new JsonSerializerOptions{PropertyNamingPolicy=JsonNamingPolicy.CamelCase,WriteIndented=true};
    var json=JsonSerializer.Serialize(cmp,options);
    Assert(!json.Contains(home,StringComparison.Ordinal)&&!json.Contains("999.90")&&!json.Contains("333.3"));
    using var output=new FileStream(FileOf("comparison.json"),FileMode.CreateNew,FileAccess.Write,FileShare.None);
    using var writer=new StreamWriter(output);writer.Write(json);
    Assert(Hash(FileOf(beforeName))==beforeHash&&Hash(FileOf(afterName))==afterHash);
});
Console.WriteLine($"DAILY_COMPARE: PASS={pass} FAIL={fail}");
Console.WriteLine($"Source SHA256 before {beforeHash}");
Console.WriteLine($"Source SHA256 after {afterHash}");
return fail==0?0:1;
