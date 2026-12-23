using System.IO.Compression;
using System.Security.Cryptography;
using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;
using SkyPilot.Daily.Office;
using SkyPilot.OfficeLocal;

if(!OperatingSystem.IsLinux())return 3;
if(args.Length!=1)throw new ArgumentException("Supply caller-owned test artifact directory.");
string temp=Path.GetFullPath(args[0]);
if(Directory.Exists(temp))throw new Exception("Test artifact directory must be new.");
Directory.CreateDirectory(temp,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute);
string PathFor(string basename)=>Path.Combine(temp,basename+".xlsx");
void Create(string name,Action<WorkbookPart,Sheets>? edit=null)
{
    using var file=new FileStream(PathFor(name),FileMode.CreateNew,FileAccess.ReadWrite,FileShare.None);
    using var doc=SpreadsheetDocument.Create(file,SpreadsheetDocumentType.Workbook);
    var part=doc.AddWorkbookPart();var sheets=new Sheets();
    part.Workbook=new Workbook(sheets);
    AddSheet(part,sheets,"库存 主表",SheetStateValues.Visible,
        R(2,T("A2","深圳"),T("B2","金针菇"),T("C2","盒"),N("D2","12.5")),
        R(3,T("A3","深圳"),T("B3","=1+1"),T("C3","斤"),N("D3","-2")),
        R(5,T("A5","深圳"),T("B5","数量公式"),T("C5","盒"),F("D5","1+1","999.9")),
        R(7,T("A7","深圳"),T("B7","隐藏数据"),T("C7","盒"),N("D7","3"),hidden:true),
        R(8,T("A8","深圳"),T("B8","缺数量"),T("C8","斤")),
        R(9,T("A9","广州"),T("B9","广州数据"),T("C9","箱"),N("D9","6")));
    AddSheet(part,sheets,"库存 分表",SheetStateValues.Visible,
        R(2,T("A2","广州"),T("B2","分表广州"),T("C2","袋"),N("D2","7")));
    AddSheet(part,sheets,"隐藏库存",SheetStateValues.Hidden,
        R(2,T("A2","隐蔽仓"),T("B2","不可展示"),T("C2","箱"),N("D2","777")));
    AddSheet(part,sheets,"非常隐藏库存",SheetStateValues.VeryHidden,
        R(2,T("A2","更隐蔽仓"),T("B2","不可展示"),T("C2","箱"),N("D2","888")));
    AddSheet(part,sheets,"非库存备注",SheetStateValues.Visible);
    var note=part.WorksheetParts.Last().Worksheet!;
    note.GetFirstChild<SheetData>()!.GetFirstChild<Row>()!.RemoveAllChildren();
    note.GetFirstChild<SheetData>()!.GetFirstChild<Row>()!.Append(T("A1","单纯备注"));
    note.Save();
    edit?.Invoke(part,sheets);part.Workbook.Save();
}
static Row R(uint index,Cell a,Cell b,Cell c,Cell? d=null,bool hidden=false)
{
    var r=new Row { RowIndex=index,Hidden=hidden };r.Append(a,b,c);if(d!=null)r.Append(d);return r;
}
static Cell T(string addr,string value)=>new(){CellReference=addr,DataType=CellValues.InlineString,InlineString=new InlineString(new Text(value))};
static Cell N(string addr,string value)=>new(){CellReference=addr,DataType=CellValues.Number,CellValue=new CellValue(value)};
static Cell F(string addr,string formula,string cache)=>new(){CellReference=addr,CellFormula=new CellFormula(formula),CellValue=new CellValue(cache)};
static void AddSheet(WorkbookPart part,Sheets sheets,string name,SheetStateValues state,params Row[] rows)
{
    var wp=part.AddNewPart<WorksheetPart>();
    var data=new SheetData(R(1,T("A1","仓库"),T("B1","商品"),T("C1","单位"),T("D1","数量")));
    data.Append(rows);wp.Worksheet=new Worksheet(data);wp.Worksheet.Save();
    sheets.Append(new Sheet { Id=part.GetIdOfPart(wp),Name=name,State=state,SheetId=(uint)sheets.ChildElements.Count+1 });
}
static string Hash(string file){using var input=File.OpenRead(file);return Convert.ToHexString(SHA256.HashData(input));}
int fail=0,pass=0;
void Test(string s,Action fn){try{fn();Console.WriteLine("PASS "+s);pass++;}catch(Exception ex){Console.WriteLine("FAIL "+s+" "+ex);fail++;}}
void Check(bool b){if(!b)throw new Exception("assertion mismatch");}
void Deny(Action fn){try{fn();}catch(Exception ex)when(ex is IOException or InvalidDataException or ArgumentException or OperationCanceledException or UnauthorizedAccessException){return;}throw new Exception("unexpected acceptance");}
Create("input");
var office=new InventoryWorkbook(temp);
string original=Hash(PathFor("input"));
var index=office.Identify("input.xlsx");
var chosen=office.Preview("input.xlsx",index.SourceSha256,"库存 主表","深圳");
Test("identifies exactly two visible inventory sheets and exact per-sheet warehouses",()=>{
    Check(index.SourceSha256==original && index.Sheets.Select(s=>s.Name).SequenceEqual(["库存 主表","库存 分表"]));
    Check(index.Sheets[0].Warehouses.SequenceEqual(["广州","深圳"])&&index.Sheets[1].Warehouses.SequenceEqual(["广州"]));
    Check(index.Warnings.Any(w=>w.Contains("隐藏工作表")));
});
Test("exact sheet + warehouse names, no guessed alias, hidden/very hidden denied",()=>{
    foreach(var name in new[]{"隐藏库存","非常隐藏库存","非库存备注","库存主表",""}){
        Deny(()=>office.Preview("input.xlsx",original,name,""));
    }
    Deny(()=>office.Preview("input.xlsx",original,"库存 主表","深圳仓"));
    Check(office.Preview("input.xlsx",original,"库存 分表","广州").Rows.Single().Quantity==7);
    Check(office.Preview("input.xlsx",original,"库存 主表","").Rows.Length==6);
});
Test("known quantities by unit, negative, ignored cached formula, missing, hidden row disclosed, actual source row",()=>{
    Check(chosen.Rows.Select(r=>r.SourceRow).SequenceEqual([2,3,5,7,8])&&chosen.HiddenRows==1);
    Check(chosen.Rows[1].Product=="=1+1"&&chosen.Rows[1].Negative);
    Check(chosen.Rows[2].Quantity==null&&chosen.Rows[2].State==QuantityState.FormulaUnknown&&chosen.Rows[4].State==QuantityState.Missing);
    Check(chosen.UnitBalances.Single(b=>b.Unit=="盒") is { SumOfKnown:15.5m, KnownRows:2, UnknownRows:1 });
    Check(chosen.UnitBalances.Single(b=>b.Unit=="斤") is { SumOfKnown:-2m, KnownRows:1, UnknownRows:1 });
});
Test("verified XLSX bytes; caller writes only own synthetic attachment for independent reopen",()=>{
    var bytes=office.RenderVerified("input.xlsx",chosen);
    Check(bytes.Length>0&&Hash(PathFor("input"))==original&&!File.Exists(PathFor("exported")));
    using(var f=new FileStream(PathFor("exported"),FileMode.CreateNew,FileAccess.Write,FileShare.None))f.Write(bytes);
    using var doc=SpreadsheetDocument.Open(new MemoryStream(bytes),false);
    Check(!new DocumentFormat.OpenXml.Validation.OpenXmlValidator().Validate(doc).Any());
    Check(doc.WorkbookPart!.WorksheetParts.Single().Worksheet!.Descendants<Cell>().All(c=>c.CellFormula is null));
});
Test("client path, rooted path, wrong extension, symlink and permission scope denied",()=>{
    foreach(var name in new[]{"../input.xlsx",PathFor("input"),"input.xlsm","input.XLSX","\\test.invalid\\input.xlsx","./input.xlsx","in put.xlsx"})
        Deny(()=>office.Identify(name));
    File.CreateSymbolicLink(PathFor("symlink"),PathFor("input"));
    Deny(()=>office.Identify("symlink.xlsx"));
    var nonPrivate=Path.Combine(temp,"nonprivate");Directory.CreateDirectory(nonPrivate,UnixFileMode.UserRead|UnixFileMode.UserWrite|UnixFileMode.UserExecute|UnixFileMode.GroupRead);
    Deny(()=>new InventoryWorkbook(nonPrivate));
    var possible=Path.Combine(temp,"rootlink");Directory.CreateSymbolicLink(possible,temp);
    Deny(()=>new InventoryWorkbook(possible));
});
Test("changed input hash, foreign owner, wrong slot, and cancellation deny release",()=>{
    Create("changed");var other=office.Identify("changed.xlsx");
    var old=office.Preview("changed.xlsx",other.SourceSha256,"库存 主表","深圳");
    Deny(()=>office.Preview("input.xlsx",new string('0',64),"库存 主表","深圳"));
    Deny(()=>new InventoryWorkbook(temp).RenderVerified("input.xlsx",chosen));
    Deny(()=>office.RenderVerified("changed.xlsx",chosen));
    File.AppendAllText(PathFor("changed"),"SYNTHETIC MUTATION");
    Deny(()=>office.RenderVerified("changed.xlsx",old));
    var stop=new CancellationToken(true);Deny(()=>office.RenderVerified("input.xlsx",chosen,stop));Deny(()=>office.Identify("input.xlsx",stop));
});
Test("external relationships, VBA package, bad zip, and out-of-budget file rejected",()=>{
    Create("external", (part,_)=>part.WorksheetParts.First().AddHyperlinkRelationship(new Uri("https://not-contacted.invalid/static-test"),true));
    Deny(()=>office.Identify("external.xlsx"));
    Create("macro");using(var file=SpreadsheetDocument.Open(PathFor("macro"),true))file.ChangeDocumentType(SpreadsheetDocumentType.MacroEnabledWorkbook);
    Deny(()=>office.Identify("macro.xlsx"));
    File.WriteAllText(PathFor("bad"),"not a workbook");Deny(()=>office.Identify("bad.xlsx"));
    using(var f=new FileStream(PathFor("big"),FileMode.CreateNew,FileAccess.Write))f.SetLength(InventoryWorkbook.MaxUploadBytes+1L);
    Deny(()=>office.Identify("big.xlsx"));
});
Test("duplicate sheet names, ambiguous headings, malformed worksheet and unsupported structures rejected",()=>{
    Create("dupsheet",(_,s)=>s.Elements<Sheet>().ElementAt(1).Name="库存 主表");
    Deny(()=>office.Identify("dupsheet.xlsx"));
    Create("dupheader",(part,_)=>{
        var ws=part.WorksheetParts.First().Worksheet!;
        ws.GetFirstChild<SheetData>()!.GetFirstChild<Row>()!.Append(T("E1","数量"));ws.Save();
    });
    Deny(()=>office.Identify("dupheader.xlsx"));
    Create("merged",(part,_)=>{
        var ws=part.WorksheetParts.First().Worksheet!;
        ws.Append(new MergeCells(new MergeCell{Reference="A2:B2"}));ws.Save();
    });
    Deny(()=>office.Identify("merged.xlsx"));
});
Test("input remains byte-identical after all public operations",()=>Check(Hash(PathFor("input"))==original));
Console.WriteLine($"DAILY_OFFICE: PASS={pass} FAIL={fail}");
Console.WriteLine("Source SHA256 "+original);
return fail==0?0:1;
