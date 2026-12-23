using System.Globalization;
using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Spreadsheet;
using SkyPilot.Daily.Office;

namespace SkyPilot.OfficeLocal;

internal static partial class WorkbookFiles {
    static readonly string[] OutputCols=["仓库","商品","单位","数量","来源行","异常"];
    static Cell Txt(string addr,string v)=>new(){CellReference=addr,DataType=CellValues.InlineString,InlineString=new InlineString(new Text(v){Space=SpaceProcessingModeValues.Preserve})};
    static Cell Numeric(string addr,string n)=>new(){CellReference=addr,DataType=CellValues.Number,CellValue=new CellValue(n)};
    static string[] Values(WorkbookRow r)=>[r.Warehouse,r.Product,r.Unit,r.Quantity?.ToString(CultureInfo.InvariantCulture)??"",r.SourceRow.ToString(CultureInfo.InvariantCulture),r.Note];
    internal static byte[] MakeOutput(WorkbookPreview p,CancellationToken ct){
        using var mem=new MemoryStream();
        using(var doc=SpreadsheetDocument.Create(mem,SpreadsheetDocumentType.Workbook)){
            var wb=doc.AddWorkbookPart();wb.Workbook=new Workbook();var w=wb.AddNewPart<WorksheetPart>();
            var data=new SheetData();w.Worksheet=new Worksheet(data);
            // An inline text cell has more XML nodes than a shared-string reference.
            // Keep the same parser budgets, but encode large verified outputs more
            // compactly rather than truncating rows or raising the input boundary.
            var compact=p.Rows.Length>10_000;
            var strings=compact?new SharedStringTable():null;
            if(strings is not null)wb.AddNewPart<SharedStringTablePart>().SharedStringTable=strings;
            var indices=compact?new Dictionary<string,int>(StringComparer.Ordinal):null;
            Cell WriteText(string address,string value){
                if(strings is null||indices is null)return Txt(address,value);
                if(!indices.TryGetValue(value,out int index)){
                    index=indices.Count;
                    indices.Add(value,index);
                    strings.Append(new SharedStringItem(new Text(value){Space=SpaceProcessingModeValues.Preserve}));
                }
                return new(){CellReference=address,DataType=CellValues.SharedString,CellValue=new CellValue(index.ToString(CultureInfo.InvariantCulture))};
            }
            var h=new Row(){RowIndex=1};for(int j=0;j<OutputCols.Length;j++)h.Append(WriteText($"{(char)('A'+j)}1",OutputCols[j]));data.Append(h);
            for(var i=0;i<p.Rows.Length;i++){ct.ThrowIfCancellationRequested();var values=Values(p.Rows[i]);var index=(uint)i+2;
                var row=new Row(){RowIndex=index};for(int j=0;j<values.Length;j++){
                    string addr=$"{(char)('A'+j)}{index}";
                    row.Append(j==4||(j==3&&values[j]!="")?Numeric(addr,values[j]):WriteText(addr,values[j]));
                }data.Append(row);
            }
            wb.Workbook.Append(new Sheets(new Sheet(){Id=wb.GetIdOfPart(w),SheetId=1,Name="筛选结果"}));
            strings?.Save();w.Worksheet.Save();wb.Workbook.Save();
        }
        if(mem.Length>PackageBoundary.MaxFile)throw new WorkbookOutputLimitException();
        mem.Position=0;
        try{VerifyOutput(mem,p,ct);}
        catch(InvalidDataException ex) when(ex.Message is "工作簿部件数超限。" or "工作簿解压尺寸超限。" or "XML 复杂度超出支持范围。" or "部件清单超限。")
        {throw new WorkbookOutputLimitException(ex);}
        return mem.ToArray();
    }
    static void VerifyOutput(Stream stream,WorkbookPreview p,CancellationToken ct){
        PackageBoundary.Check(stream,ct);using var doc=SpreadsheetDocument.Open(stream,false,Settings);
        var wb=doc.WorkbookPart??throw new InvalidDataException("结果无主部件。");
        var data=wb.WorksheetParts.Single().Worksheet?.GetFirstChild<SheetData>()??throw new InvalidDataException("结果无工作表。");
        var shared=wb.SharedStringTablePart?.SharedStringTable?.Elements<SharedStringItem>().Select(Str).ToArray()??[];
        bool compact=p.Rows.Length>10_000;
        if(compact!=(shared.Length>0))throw new InvalidDataException("结果文本存储类型不一致。");
        int i=0;foreach(var row in data.Elements<Row>()){ct.ThrowIfCancellationRequested();
            if(i>p.Rows.Length)throw new InvalidDataException("多余结果行。");
            var vals=i==0?OutputCols:Values(p.Rows[i-1]);var cs=row.Elements<Cell>().ToArray();
            if(row.RowIndex?.Value!=(uint)(i+1)||cs.Length!=vals.Length)throw new InvalidDataException("结果表行结构不一致。");
            for(int j=0;j<cs.Length;j++){
                bool numeric=i>0&&(j==4||j==3&&vals[j]!="");
                if(cs[j].CellReference?.Value!=$"{(char)('A'+j)}{i+1}"||cs[j].CellFormula!=null ||
                    cs[j].DataType?.Value!=(numeric?CellValues.Number:compact?CellValues.SharedString:CellValues.InlineString) || GetText(cs[j],shared,false)!=vals[j])
                    throw new InvalidDataException("结果单元格值或类型不一致。");
            }i++;
        }
        if(i!=p.Rows.Length+1)throw new InvalidDataException("结果行数不一致。");
    }
}
