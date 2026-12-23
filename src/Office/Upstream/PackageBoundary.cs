using System.IO.Compression;
using System.Xml;
using System.Xml.Linq;

namespace SkyPilot.OfficeLocal;

/// Offline policy, more restrictive than Excel: application reads passive tabular .xlsx only.
internal static class PackageBoundary
{
    internal const long MaxFile = 16L * 1024 * 1024;
    const long MaxPart = 8L * 1024 * 1024, MaxRaw = 32L * 1024 * 1024;
    static readonly HashSet<string> Kinds = new(StringComparer.OrdinalIgnoreCase) {
        "application/vnd.openxmlformats-package.relationships+xml", "application/xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.table+xml",
        "application/vnd.openxmlformats-officedocument.theme+xml",
        "application/vnd.openxmlformats-package.core-properties+xml",
        "application/vnd.openxmlformats-officedocument.extended-properties+xml",
        "application/vnd.openxmlformats-officedocument.custom-properties+xml"
    };
    static readonly HashSet<string> RelationKinds = new(StringComparer.Ordinal) {
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/table",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/theme",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/extended-properties",
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties",
        "http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties"
    };
    internal static string LocalPath(string path, bool mustExist)
    {
        if (string.IsNullOrWhiteSpace(path) || !Path.IsPathFullyQualified(path) ||
            path.StartsWith(@"\\", StringComparison.Ordinal) || path.StartsWith("//",StringComparison.Ordinal))
            throw new ArgumentException("请选择本机磁盘上的完整 .xlsx 文件路径。");
        string full=Path.GetFullPath(path);
        if (!Path.GetExtension(full).Equals(".xlsx", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("仅支持未加密的 .xlsx 文件，不支持宏工作簿。");
        var root=Path.GetPathRoot(full)!;
        if (OperatingSystem.IsWindows() && (new DriveInfo(root).DriveType != DriveType.Fixed &&
            new DriveInfo(root).DriveType != DriveType.Removable))
            throw new IOException("只支持本机磁盘，不使用网络共享或映射盘。");
        var relative=full[root.Length..];
        foreach(var segment in relative.Split(Path.DirectorySeparatorChar,Path.AltDirectorySeparatorChar)){
            if(segment.Length==0 || segment.EndsWith('.') || segment.EndsWith(' ') || segment.Contains(':') ||
               segment.Any(char.IsControl)) throw new IOException("不支持此路径。");
            var stem=segment.Split('.')[0].ToUpperInvariant();
            if(stem is "CON" or "PRN" or "AUX" or "NUL" or "CONIN$" or "CONOUT$" ||
               System.Text.RegularExpressions.Regex.IsMatch(stem,@"^(COM|LPT)[0-9¹²³]$"))
                throw new IOException("不支持设备路径。");
        }
        var parents=new Stack<string>();
        for(var d=Path.GetDirectoryName(full); !string.IsNullOrEmpty(d); d=Path.GetDirectoryName(d))parents.Push(d);
        while(parents.TryPop(out string? p))
            SafeEntry(p,true);
        if(mustExist) SafeEntry(full,false);
        return full;
    }
    static void SafeEntry(string p, bool dir){
        var a=File.GetAttributes(p);
        if((a & (FileAttributes.ReparsePoint|FileAttributes.Offline|(FileAttributes)0x40000|(FileAttributes)0x400000))!=0 ||
            a.HasFlag(FileAttributes.Directory)!=dir)
            throw new IOException("请选择普通本地文件/目录；不跟随链接或云占位符。");
    }
    internal static FileStream OpenRead(string path){
        var f=new FileStream(LocalPath(path,true),FileMode.Open,FileAccess.Read,FileShare.Read);
        if(f.Length is <=0 or >MaxFile){f.Dispose();throw new InvalidDataException("文件为空或超过 16 MiB。");}
        return f;
    }
    internal static void Check(Stream source,CancellationToken ct){
        source.Position=0;
        using var zip=new ZipArchive(source,ZipArchiveMode.Read,true);
        if(zip.Entries.Count is <3 or >320)throw new InvalidDataException("工作簿部件数超限。");
        var names=new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        long sum=0;
        byte[] buf=new byte[8192];
        foreach(var e in zip.Entries){
            ct.ThrowIfCancellationRequested();
            var n=e.FullName;
            if(!names.Add(n)||n.Length>256||n.Split('/').Any(s=>s is "" or "." or "..") ||
                n.IndexOfAny(['\\',':','%','?','#'])>=0 || n.Any(char.IsControl) ||
                !(n.EndsWith(".xml",StringComparison.OrdinalIgnoreCase)||n.EndsWith(".rels",StringComparison.OrdinalIgnoreCase)))
                throw new InvalidDataException("包含不支持的部件、二进制对象或路径。");
            if(e.Length>MaxPart || (sum+=e.Length)>MaxRaw)throw new InvalidDataException("工作簿解压尺寸超限。");
            // Verify advertised expanded lengths before the SDK accesses parts. No extraction to disk.
            using(var input=e.Open()){long read=0;int z;
                while((z=input.Read(buf,0,buf.Length))!=0){ct.ThrowIfCancellationRequested();
                    if((read+=z)>e.Length) throw new InvalidDataException("部件尺寸不一致。");}
                if(read!=e.Length)throw new InvalidDataException("部件不完整。");
            }
            // Reject DTDs, excessive nesting, and active/non-tabular markup even in an
            // otherwise passive-looking package. This also bounds SDK DOM construction.
            using(var rs=e.Open())
            using(var reader=XmlReader.Create(rs,new XmlReaderSettings{DtdProcessing=DtdProcessing.Prohibit,XmlResolver=null,
                    MaxCharactersInDocument=MaxPart,IgnoreComments=true})){
                int nodes=0;
                while(reader.Read()){
                    if((++nodes&1023)==0)ct.ThrowIfCancellationRequested();
                    if(reader.Depth>64||nodes>400_000||reader.AttributeCount>96)
                        throw new InvalidDataException("XML 复杂度超出支持范围。");
                    if(reader.NodeType!=XmlNodeType.Element)continue;
                    if(reader.LocalName is "externalReference" or "oleObject" or "hyperlink" or "connection" or "ddeLink" or "webPublishObject")
                        throw new InvalidDataException("拒绝链接、嵌入或外部数据。");
                    if(reader.LocalName=="f" && reader.GetAttribute("t") is "array" or "dataTable")
                        throw new InvalidDataException("不采信数组或数据表公式的外溢缓存。");
                }
            }
            if(n.Equals("[Content_Types].xml",StringComparison.OrdinalIgnoreCase) || n.EndsWith(".rels",StringComparison.OrdinalIgnoreCase)){
                if(e.Length>256*1024)throw new InvalidDataException("部件清单超限。");
                using var input=e.Open();
                using var xml=XmlReader.Create(input,new XmlReaderSettings { DtdProcessing=DtdProcessing.Prohibit, XmlResolver=null,MaxCharactersInDocument=256*1024 });
                var doc=XDocument.Load(xml);
                bool rel=n.EndsWith(".rels",StringComparison.OrdinalIgnoreCase);
                var ns=rel?"http://schemas.openxmlformats.org/package/2006/relationships":"http://schemas.openxmlformats.org/package/2006/content-types";
                if(doc.Root?.Name!=XName.Get(rel?"Relationships":"Types",ns))throw new InvalidDataException("无法识别部件清单。");
                foreach(var item in doc.Root.Elements()){
                    if(rel){
                        string target=(string?)item.Attribute("Target")??"";
                        if(item.Name!=XName.Get("Relationship",ns)||!RelationKinds.Contains((string?)item.Attribute("Type")??"") ||
                          ((string?)item.Attribute("TargetMode") is not (null or "Internal")) ||
                          target.Length==0||target.StartsWith("//")||target.IndexOfAny(['\\',':','%','?','#'])>=0)
                            throw new InvalidDataException("拒绝外链、超链接、连接、嵌入或不支持的关系。");
                    } else if((item.Name!=XName.Get("Override",ns) && item.Name!=XName.Get("Default",ns)) ||
                              !Kinds.Contains((string?)item.Attribute("ContentType")??""))
                        throw new InvalidDataException("拒绝宏、嵌入对象或超出支持范围的内容类型。");
                }
            }
        }
        if(!names.Contains("[Content_Types].xml")||!names.Contains("_rels/.rels"))throw new InvalidDataException("不是有效的 .xlsx。");
        source.Position=0;
    }
}

