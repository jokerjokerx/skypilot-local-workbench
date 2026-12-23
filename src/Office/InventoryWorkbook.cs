using System.Collections.Immutable;
using System.Security.Cryptography;
using System.Text.RegularExpressions;
using DocumentFormat.OpenXml.Packaging;
using SkyPilot.OfficeLocal;

namespace SkyPilot.Daily.Office;

public sealed class WorkbookOutputLimitException(Exception? inner=null):IOException("生成的工作簿超出本机导出验证上限。",inner);

public sealed record SheetIndex(string Name,ImmutableArray<string> Warehouses);
public sealed record WorkbookIndex(string SourceSha256,ImmutableArray<SheetIndex> Sheets,ImmutableArray<string> Warnings);

public sealed class InventoryPreview
{
    internal InventoryPreview(InventoryWorkbook owner,WorkbookPreview parsed){Owner=owner;Parsed=parsed;}
    internal InventoryWorkbook Owner{get;}
    internal WorkbookPreview Parsed{get;}
    public string SourceSha256=>Parsed.SourceSha256;
    public string SheetName=>Parsed.SheetName;
    public string Warehouse=>Parsed.Warehouse;
    public ImmutableArray<WorkbookRow> Rows=>Parsed.Rows;
    public ImmutableArray<UnitBalance> UnitBalances=>Parsed.UnitBalances;
    public ImmutableArray<string> Warnings=>Parsed.Warnings;
    public int HiddenRows=>Parsed.HiddenRows;
}

/// <summary>Local, read-only pipeline over files created by a trusted upload handler in its private staging directory.
/// This library never creates an upload, opens user-selected paths, publishes a file, or grants a download authorization.</summary>
public sealed class InventoryWorkbook
{
    public const int MaxUploadBytes=16*1024*1024;
    private const UnixFileMode GroupOrOther=UnixFileMode.GroupRead|UnixFileMode.GroupWrite|UnixFileMode.GroupExecute|
        UnixFileMode.OtherRead|UnixFileMode.OtherWrite|UnixFileMode.OtherExecute;
    private static readonly Regex Slot=new(@"\A[A-Za-z0-9_-]{1,80}\.xlsx\z",RegexOptions.CultureInvariant|RegexOptions.NonBacktracking);
    private readonly string directory;

    public InventoryWorkbook(string stagingDirectory)
    {
        ArgumentException.ThrowIfNullOrWhiteSpace(stagingDirectory);
        if(!Path.IsPathFullyQualified(stagingDirectory))throw new ArgumentException("需要完整的本机暂存目录。",nameof(stagingDirectory));
        directory=Path.GetFullPath(stagingDirectory);
        _=PackageBoundary.LocalPath(Path.Combine(directory,"not-created-validation.xlsx"),false);
        CheckPrivateDirectory();
    }

    public WorkbookIndex Identify(string stagedFileName,CancellationToken ct=default)
    {
        ct.ThrowIfCancellationRequested();
        var parsed=Parse(()=>WorkbookFiles.ReadCatalog(Resolve(stagedFileName),ct));
        var list=parsed.Select(p=>new SheetIndex(p.SheetName,p.Rows.Select(r=>r.Warehouse)
            .Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToImmutableArray())).ToImmutableArray();
        var warnings=parsed.SelectMany(p=>p.Warnings).Distinct(StringComparer.Ordinal).ToImmutableArray();
        ct.ThrowIfCancellationRequested();
        return new(parsed[0].SourceSha256,list,warnings);
    }

    public InventoryPreview Preview(string stagedFileName,string expectedSha256,string sheetName,string warehouse,CancellationToken ct=default)
    {
        ct.ThrowIfCancellationRequested();
        ArgumentNullException.ThrowIfNull(expectedSha256);
        if(expectedSha256.Length!=64||expectedSha256.Any(c=>!char.IsAsciiHexDigit(c)))throw new ArgumentException("工作簿已失去原预览身份。");
        var p=Parse(()=>WorkbookFiles.PreviewSheet(Resolve(stagedFileName),sheetName,warehouse,ct));
        if(!p.SourceSha256.Equals(expectedSha256,StringComparison.OrdinalIgnoreCase))throw new InvalidDataException("源工作簿已变化，请重新选择。");
        if(warehouse.Length>0&&p.Rows.IsEmpty)throw new InvalidDataException("在指定可见工作表中未找到该仓库的精确名称。");
        return new(this,p);
    }

    public byte[] RenderVerified(string stagedFileName,InventoryPreview preview,CancellationToken ct=default)
    {
        ArgumentNullException.ThrowIfNull(preview);
        ct.ThrowIfCancellationRequested();
        var path=Resolve(stagedFileName);
        if(!ReferenceEquals(preview.Owner,this)||!path.Equals(preview.Parsed.SourcePath,StringComparison.Ordinal))
            throw new InvalidDataException("该预览不属于这次本机暂存文件。");
        using var input=PackageBoundary.OpenRead(path);
        void SameFile(Stream content){
            if(Convert.ToHexString(SHA256.HashData(content))!=preview.SourceSha256)
                throw new InvalidDataException("源工作簿已变化，请重新预览。");
            ct.ThrowIfCancellationRequested();
        }
        SameFile(input);
        // Reuses existing writer and independent package/cell read-back; no SaveNew or Windows APIs.
        var data=Parse(()=>WorkbookFiles.MakeOutput(preview.Parsed,ct));
        using var latest=PackageBoundary.OpenRead(Resolve(stagedFileName));
        SameFile(latest);
        return data;
    }

    private string Resolve(string stagedFileName)
    {
        ArgumentNullException.ThrowIfNull(stagedFileName);
        if(!Slot.IsMatch(stagedFileName))throw new ArgumentException("不接受客户端路径；只接受服务端以随机标识暂存的 .xlsx 文件。",nameof(stagedFileName));
        CheckPrivateDirectory();
        return PackageBoundary.LocalPath(Path.Combine(directory,stagedFileName),true);
    }

    private void CheckPrivateDirectory()
    {
        if(OperatingSystem.IsLinux() && (File.GetUnixFileMode(directory)&GroupOrOther)!=0)
            throw new UnauthorizedAccessException("工作簿暂存目录必须只允许当前服务用户进入。");
    }

    private static T Parse<T>(Func<T> parse)
    {
        try{return parse();}
        catch(Exception ex) when(ex is OpenXmlPackageException or System.Xml.XmlException or FormatException or
            KeyNotFoundException or InvalidOperationException or ArgumentOutOfRangeException or OverflowException)
        {throw new InvalidDataException("工作簿结构不支持或字段无法明确辨识。",ex);}
    }
}
