using System.Buffers.Binary;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Xml;
using System.Xml.Linq;

// Reads one explicitly submitted, in-memory package. No extraction to disk, external resolver,
// relationship navigation, Office process, provider, arbitrary stream path or automatic action.
internal sealed class LocalDocx:IDisposable {
    internal const int RawMax=4*1024*1024,B64Max=((RawMax+2)/3)*4,JsonMax=B64Max+256,TextMax=30000,EntryMax=256;
    private const long ExpandedMax=24*1024*1024;
    internal sealed class Problem(int status,string message):Exception(message){internal int Status{get;}=status;}
    internal sealed record Content(string Text,int Paragraphs,int TableRows,string[] Limitations);
    private static Problem Bad(string msg="不是受支持的常规 DOCX 包，或其内部结构不一致。")=>new(400,msg);
    private static Problem Big(string msg="文档内容超出本机安全处理上限，未返回部分文字。")=>new(413,msg);
    private readonly object gate=new();private CancellationTokenSource? active;private bool closed;
    internal sealed class Lease(LocalDocx owner,CancellationTokenSource source):IDisposable {
        internal CancellationToken Token{get;}=source.Token;
        public void Dispose(){lock(owner.gate){if(owner.active==source)owner.active=null;source.Dispose();}}
    }
    internal Lease Begin(CancellationToken ct){lock(gate){
        if(closed)throw new Problem(503,"本机文档服务已关闭。");
        if(active!=null)throw new Problem(429,"已有文件正在提取，请等待或停止。");
        active=CancellationTokenSource.CreateLinkedTokenSource(ct);active.CancelAfter(TimeSpan.FromSeconds(20));
        return new Lease(this,active);
    }}
    internal void Stop(){lock(gate){active?.Cancel();}}
    public void Dispose(){lock(gate){closed=true;active?.Cancel();}}

    internal static async Task<string> ReadEnvelopeAsync(string? type,long? length,Stream body,CancellationToken ct){
        if(!string.Equals(type?.Split(';',2)[0].Trim(),"application/json",StringComparison.OrdinalIgnoreCase))throw Bad("正文提取只接受 JSON。");
        if(length>JsonMax)throw Big("DOCX 原文件限 4 MiB。");
        using var m=new MemoryStream();byte[] buf=new byte[16384];try{
            while(true){int n=await body.ReadAsync(buf,ct);if(n==0)break;if(m.Length+n>JsonMax)throw Big("DOCX 原文件限 4 MiB。");m.Write(buf,0,n);}
            ct.ThrowIfCancellationRequested();
            using var d=JsonDocument.Parse(m.GetBuffer().AsMemory(0,(int)m.Length),new JsonDocumentOptions{MaxDepth=3});
            if(d.RootElement.ValueKind!=JsonValueKind.Object)throw Bad("仅接受一个 base64 文件字段。");
            string? value=null;
            foreach(var p in d.RootElement.EnumerateObject()){
                if(value!=null||!p.NameEquals("base64")||p.Value.ValueKind!=JsonValueKind.String)throw Bad("仅接受一个 base64 文件字段。");
                value=p.Value.GetString();
            }
            return value??throw Bad("没有选择文档。");
        }catch(JsonException){throw Bad("JSON 格式无效。");}
        catch(InvalidOperationException){throw Bad("文件字段编码无效。");}
        finally{CryptographicOperations.ZeroMemory(buf);if(m.TryGetBuffer(out var segment)&&segment.Array!=null)CryptographicOperations.ZeroMemory(segment.Array);}
    }
    internal static byte[] Decode(string s){
        if(s.Length>B64Max)throw Big("DOCX 原文件限 4 MiB。");
        if(s.Length<4||s.Length%4!=0)throw Bad("文件编码无效。");
        int pad=s.EndsWith("==",StringComparison.Ordinal)?2:s.EndsWith('=')?1:0;
        int len=s.Length/4*3-pad;if(len>RawMax)throw Big("DOCX 原文件限 4 MiB。");
        byte[] raw=new byte[len];
        if(!Convert.TryFromBase64String(s,raw,out int n)||n!=len||!string.Equals(s,Convert.ToBase64String(raw),StringComparison.Ordinal)){
            CryptographicOperations.ZeroMemory(raw);throw Bad("文件编码无效。");
        }
        return raw;
    }
    internal sealed record Part(uint Compressed,uint Expanded,uint Checksum);
    private static ushort U16(ReadOnlySpan<byte> b,int i)=>BinaryPrimitives.ReadUInt16LittleEndian(b[i..]);
    private static uint U32(ReadOnlySpan<byte> b,int i)=>BinaryPrimitives.ReadUInt32LittleEndian(b[i..]);
    // Count and bound the central directory before ZipArchive materializes entries.
    internal static Dictionary<string,Part> Index(byte[] raw,CancellationToken ct){
        if(raw.Length<22||U32(raw,0)!=0x04034b50)throw Bad();
        int end=-1;for(int i=raw.Length-22;i>=Math.Max(0,raw.Length-65557);i--){
            if(U32(raw,i)==0x06054b50&&U16(raw,i+20)==raw.Length-i-22){end=i;break;}
        }
        if(end<0||U16(raw,end+4)!=0||U16(raw,end+6)!=0||U16(raw,end+8)!=U16(raw,end+10))throw Bad();
        int count=U16(raw,end+10);uint clen=U32(raw,end+12),start=U32(raw,end+16);
        if(count>EntryMax||clen>256*1024)throw Big("包内条目或目录超限。");
        if(count<1||(ulong)start+clen!=(ulong)end)throw Bad();
        int pos=(int)start;long sum=0;var entries=new Dictionary<string,Part>(StringComparer.Ordinal);
        var collisions=new HashSet<string>(StringComparer.OrdinalIgnoreCase);var ranges=new List<(int Start,int End)>();
        for(int i=0;i<count;i++){
            ct.ThrowIfCancellationRequested();if(pos>end-46||U32(raw,pos)!=0x02014b50)throw Bad();
            int flags=U16(raw,pos+8),method=U16(raw,pos+10),n=U16(raw,pos+28),ex=U16(raw,pos+30),comment=U16(raw,pos+32);
            uint packed=U32(raw,pos+20),length=U32(raw,pos+24),offset=U32(raw,pos+42);
            if(n is <1 or >240||pos+(long)46+n+ex+comment>end||U16(raw,pos+34)!=0||method is not (0 or 8)||(flags & ~0x80e)!=0)throw Bad();
            if(length>ExpandedMax||(sum+=length)>ExpandedMax)throw Big("文档包声明的展开大小超限。");
            if(offset>start||start-offset<30||packed>start||packed>int.MaxValue)throw Bad();
            string name=new UTF8Encoding(false,true).GetString(raw,pos+46,n);
            string trimmed=name.EndsWith('/')?name[..^1]:name;
            if(trimmed.Length==0||trimmed.Split('/').Any(part=>part is "" or "." or "..")||name.Any(ch=>char.IsControl(ch)||ch is '\\' or ':' or '%')||!collisions.Add(trimmed))throw Bad();
            int at=(int)offset;
            if(U32(raw,at)!=0x04034b50||U16(raw,at+6)!=flags||U16(raw,at+8)!=method||U16(raw,at+26)!=n)throw Bad();
            int begin=at+30+n+U16(raw,at+28);long finish=(long)begin+packed;
            if(begin>start||finish>start||!raw.AsSpan(at+30,n).SequenceEqual(raw.AsSpan(pos+46,n)))throw Bad();
            if((flags&8)==0&&(U32(raw,at+14)!=U32(raw,pos+16)||U32(raw,at+18)!=packed||U32(raw,at+22)!=length))throw Bad();
            if(method==0&&length!=packed)throw Bad();
            ranges.Add((at,(int)finish));entries.Add(name,new(packed,length,U32(raw,pos+16)));pos+=46+n+ex+comment;
        }
        if(pos!=end)throw Bad();
        ranges.Sort((a,b)=>a.Start.CompareTo(b.Start));for(int i=1;i<ranges.Count;i++)if(ranges[i].Start<ranges[i-1].End)throw Bad();
        return entries;
    }
    private static readonly uint[] CrcTable=Enumerable.Range(0,256).Select(i=>{uint c=(uint)i;for(int k=0;k<8;k++)c=(c&1)==0?c>>1:(c>>1)^0xedb88320u;return c;}).ToArray();
    internal static XDocument XmlPart(ZipArchive zip,Dictionary<string,Part> index,string fixedName,int cap,CancellationToken token){
        if(!index.TryGetValue(fixedName,out var meta)||zip.GetEntry(fixedName) is not { } entry)throw Bad("缺少必要的 DOCX 内部部件。");
        if(meta.Expanded>cap||entry.Length>cap)throw Big("一个文档 XML 部件过大。");
        if(entry.Length!=meta.Expanded||entry.CompressedLength!=meta.Compressed)throw Bad();
        byte[] raw=new byte[meta.Expanded];try{
            using(var s=entry.Open()){
                uint crc=0xffffffffu;int i=0;
                while(i<raw.Length){token.ThrowIfCancellationRequested();int n=s.Read(raw,i,Math.Min(16384,raw.Length-i));if(n==0)throw Bad();
                    for(int j=i;j<i+n;j++)crc=CrcTable[(byte)(crc^raw[j])]^(crc>>8);i+=n;}
                if(s.ReadByte()!=-1||~crc!=meta.Checksum)throw Bad();
            }
            var opt=new XmlReaderSettings{DtdProcessing=DtdProcessing.Prohibit,XmlResolver=null,MaxCharactersInDocument=cap,MaxCharactersFromEntities=1024,IgnoreComments=true,IgnoreProcessingInstructions=false,CheckCharacters=true};
            using var mem=new MemoryStream(raw,false);int nodes=0;
            using(var reader=XmlReader.Create(mem,opt)){while(reader.Read()){
                if((++nodes&127)==0)token.ThrowIfCancellationRequested();
                if(nodes>50000||reader.Depth>48||reader.AttributeCount>96)throw Big("文档 XML 的节点数、深度或属性数超限。");
                if(reader.NodeType==XmlNodeType.ProcessingInstruction)throw Bad("不支持带处理指令的文档。");
            }}
            token.ThrowIfCancellationRequested();mem.Position=0;using var xml=XmlReader.Create(mem,opt);
            var doc=XDocument.Load(xml,LoadOptions.PreserveWhitespace);token.ThrowIfCancellationRequested();return doc;
        }finally{CryptographicOperations.ZeroMemory(raw);}
    }
    private static readonly XNamespace PkgTypes="http://schemas.openxmlformats.org/package/2006/content-types",PkgRels="http://schemas.openxmlformats.org/package/2006/relationships";
    private const string MainMime="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml", StylesMime="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml";
    private const string Transitional="http://schemas.openxmlformats.org/wordprocessingml/2006/main", Strict="http://purl.oclc.org/ooxml/wordprocessingml/main";
    private static bool Kind(XElement x,string name)=>((string?)x.Attribute("Type")) is string t &&
       (t=="http://schemas.openxmlformats.org/officeDocument/2006/relationships/"+name||t=="http://purl.oclc.org/ooxml/officeDocument/relationships/"+name);
    private static bool FixedRel(XElement x,string simple,string rooted)=>((string?)x.Attribute("TargetMode") is null or "Internal")&&((string?)x.Attribute("Target")==simple||(string?)x.Attribute("Target")==rooted);
    internal static Content Extract(string encoded,CancellationToken token){
        token.ThrowIfCancellationRequested();var bytes=Decode(encoded);
        try{
            var idx=Index(bytes,token);
            if(idx.Keys.Any(n=>n.EndsWith("/vbaProject.bin",StringComparison.OrdinalIgnoreCase)||n.EndsWith("/vbaData.xml",StringComparison.OrdinalIgnoreCase)))throw Bad("不支持宏文档。");
            using var mem=new MemoryStream(bytes,false);using var zip=new ZipArchive(mem,ZipArchiveMode.Read,false,Encoding.UTF8);
            if(zip.Entries.Count!=idx.Count)throw Bad();
            XDocument Read(string n,int cap)=>XmlPart(zip,idx,n,cap,token);
            var types=Read("[Content_Types].xml",128*1024).Root;if(types?.Name!=PkgTypes+"Types")throw Bad();
            var overrides=types.Elements(PkgTypes+"Override").ToArray();
            if(types.Elements().Any(x=>((string?)x.Attribute("ContentType")) is string v&&(v.Contains("macroEnabled",StringComparison.OrdinalIgnoreCase)||v.Contains("vbaProject",StringComparison.OrdinalIgnoreCase))))throw Bad("不支持宏文档。");
            if(overrides.Count(x=>(string?)x.Attribute("PartName")=="/word/document.xml")!=1||
               !overrides.Any(x=>(string?)x.Attribute("PartName")=="/word/document.xml"&&(string?)x.Attribute("ContentType")==MainMime))throw Bad();
            if(overrides.Any(x=>(string?)x.Attribute("ContentType")==StylesMime&&(string?)x.Attribute("PartName")!="/word/styles.xml"))throw Bad("不支持非标准的样式位置。");
            var rootRel=Read("_rels/.rels",128*1024).Root;if(rootRel?.Name!=PkgRels+"Relationships")throw Bad();
            var mainRel=rootRel.Elements(PkgRels+"Relationship").Where(x=>Kind(x,"officeDocument")).ToArray();
            if(mainRel.Length!=1||!FixedRel(mainRel[0],"word/document.xml","/word/document.xml"))throw Bad("只接受包内固定位置的主文档。");
            bool hasStyles=idx.ContainsKey("word/styles.xml");
            XElement[] stylesRel=[];
            if(idx.ContainsKey("word/_rels/document.xml.rels")){
                var rel=Read("word/_rels/document.xml.rels",128*1024).Root;if(rel?.Name!=PkgRels+"Relationships")throw Bad();
                // Only the styles relationship is inspected. Hyperlink, attachment and image targets are NOT dereferenced.
                stylesRel=rel.Elements(PkgRels+"Relationship").Where(x=>Kind(x,"styles")).ToArray();
            }
            if((hasStyles?1:0)!=stylesRel.Length||stylesRel.Any(x=>!FixedRel(x,"styles.xml","/word/styles.xml")))throw Bad("无法确认正文样式来源。");
            var doc=Read("word/document.xml",2<<20).Root;if(doc==null||doc.Name.LocalName!="document"||doc.Name.NamespaceName is not (Transitional or Strict))throw Bad();
            XNamespace w=doc.Name.Namespace;var bodies=doc.Elements(w+"body").ToArray();if(bodies.Length!=1)throw Bad();
            if(bodies[0].Descendants().Any(x=>x.Name.Namespace==w&&x.Name.LocalName is "cellMerge" or "tcPrChange" or "trPrChange" or "tblPrChange" or "tblGridChange"))
                throw Bad("文档包含表格合并或属性修订，无法确认最终可见内容，未提取。");
            if(hasStyles){
                var styles=Read("word/styles.xml",1<<20).Root;
                if(styles?.Name!=w+"styles"||overrides.Count(x=>(string?)x.Attribute("PartName")=="/word/styles.xml"&&(string?)x.Attribute("ContentType")==StylesMime)!=1)throw Bad("无法确认正文样式。");
                if(styles.Descendants().Any(x=>Extraction.HideMarker(w,x)&&Extraction.On(w,x)))throw Bad("样式表含隐藏文字或隐藏行设置；即使样式未被使用，此版本也不提取该文档。");
            }else if(doc.Descendants().Any(x=>x.Name==w+"rStyle"||x.Name==w+"pStyle"||x.Name==w+"tblStyle"))throw Bad("缺少用于判断可见性的样式表。");
            return new Extraction(w,token).Run(bodies[0]);
        }catch(Exception e)when(e is InvalidDataException or XmlException or DecoderFallbackException or IOException or ArgumentException or OverflowException){throw Bad();}
        finally{CryptographicOperations.ZeroMemory(bytes);}
    }

    private sealed class Extraction(XNamespace w,CancellationToken token){
        private readonly StringBuilder text=new();private int paragraphs,rows,fieldDepth;private bool skipped;
        internal static bool HideMarker(XNamespace n,XElement x)=>x.Name==n+"vanish"||x.Name==n+"webHidden"||x.Name==n+"specVanish"||
            (x.Name==n+"hidden"&&x.Parent?.Name==n+"trPr");
        internal static bool On(XNamespace n,XElement x)=>((string?)x.Attribute(n+"val")) is not ("0" or "false" or "off");
        private bool Hidden(XElement? p)=>p!=null&&p.Elements().Any(x=>HideMarker(w,x)&&On(w,x));
        private static void Put(StringBuilder b,string s){if(s.Length>TextMax-b.Length)throw Big("正文超过 30,000 个 UTF-16 单元，未返回截断结果。");b.Append(s);}
        private void Line(string value){if(string.IsNullOrWhiteSpace(value))return;if(text.Length!=0)Put(text,"\n");Put(text,value);}
        private static bool BidiControl(char c)=>c is '\u061c' or '\u200e' or '\u200f' or >= '\u202a' and <= '\u202e' or >= '\u2066' and <= '\u2069';
        private void Inline(XElement el,StringBuilder b,bool pHidden){
            token.ThrowIfCancellationRequested();var name=el.Name;if(name.Namespace!=w){skipped=true;return;}
            switch(name.LocalName){
                case "r":
                    bool invisible=pHidden||Hidden(el.Element(w+"rPr"));
                    foreach(var x in el.Elements()){
                        if(x.Name==w+"fldChar"){
                            switch((string?)x.Attribute(w+"fldCharType")){case "begin":if(++fieldDepth>12)throw Big();break;case "separate":if(fieldDepth==0)throw Bad();break;
                                case "end":if(fieldDepth==0)throw Bad();fieldDepth--;break;default:throw Bad();}skipped=true;continue;
                        }
                        if(invisible||fieldDepth!=0){skipped=true;continue;}
                        if(x.Name==w+"t"){if(x.HasElements||x.Value.Any(BidiControl))throw Bad("不支持含双向控制符或异常文字结构的 DOCX。");Put(b,x.Value);}
                        else if(x.Name==w+"tab")Put(b,"\t");else if(x.Name==w+"br"||x.Name==w+"cr")Put(b,"\n");
                        else if(x.Name==w+"noBreakHyphen")Put(b,"\u2011");else if(x.Name!=w+"rPr")skipped=true;
                    }break;
                case "hyperlink":case "ins":case "moveTo":case "smartTag":foreach(var x in el.Elements())Inline(x,b,pHidden);break;
                // Includes deleted content, simple fields, embedded objects, outside namespaces, text boxes and tags.
                case "pPr":case "bookmarkStart":case "bookmarkEnd":case "proofErr":break;
                default:skipped=true;break;
            }
        }
        private string Paragraph(XElement p){
            var b=new StringBuilder();bool hidden=Hidden(p.Element(w+"pPr")?.Element(w+"rPr"));
            foreach(var x in p.Elements())Inline(x,b,hidden);
            string value=b.ToString();if(string.IsNullOrWhiteSpace(value))return "";paragraphs++;return value;
        }
        private void Table(XElement t){
            if(t.Elements().Any(x=>x.Name!=w+"tr"&&x.Name!=w+"tblPr"&&x.Name!=w+"tblGrid"))skipped=true;
            foreach(var row in t.Elements(w+"tr")){
                token.ThrowIfCancellationRequested();var trPr=row.Element(w+"trPr");
                if(Hidden(trPr)||trPr?.Element(w+"del")!=null){skipped=true;continue;}
                if(row.Elements().Any(x=>x.Name!=w+"tc"&&x.Name!=w+"trPr"))skipped=true;
                var b=new StringBuilder();bool seen=false,hasText=false;
                foreach(var cell in row.Elements(w+"tc")){
                    if(seen)Put(b,"\t");seen=true;bool first=true;
                    var tcPr=cell.Element(w+"tcPr");
                    if(tcPr?.Element(w+"cellDel")!=null||tcPr?.Elements().Any(x=>(x.Name==w+"hMerge"||x.Name==w+"vMerge")&&(string?)x.Attribute(w+"val")!="restart")==true){skipped=true;continue;}
                    foreach(var x in cell.Elements()){
                        if(x.Name==w+"tcPr")continue;
                        if(x.Name!=w+"p"){skipped=true;continue;}
                        var v=Paragraph(x);if(v.Length==0)continue;hasText=true;if(!first)Put(b,"\n");Put(b,v);first=false;
                    }
                }
                if(hasText){Line(b.ToString());rows++;}
            }
        }
        private void Blocks(XElement parent){
            foreach(var x in parent.Elements()){
                token.ThrowIfCancellationRequested();
                if(x.Name==w+"p")Line(Paragraph(x));else if(x.Name==w+"tbl")Table(x);
                else if(x.Name==w+"ins"||x.Name==w+"moveTo")Blocks(x);
                else if(x.Name!=w+"sectPr")skipped=true;
            }
        }
        internal Content Run(XElement body){
            Blocks(body);if(fieldDepth!=0)throw Bad("文档中的字段边界不完整。");token.ThrowIfCancellationRequested();
            var limits=new List<string>{"只提取常规正文段落和一级表格文字，不还原分页、颜色、条件格式、编号或 Word 打印版式。",
                "不读取页眉页脚、批注、脚注、文本框、附件或链接目标；文字仅供核对，不是操作指令。"};
            if(skipped)limits.Add("本次文档有已跳过的隐藏、修订、字段、内嵌或未支持结构；请对照原文。");
            return new(text.ToString(),paragraphs,rows,limits.ToArray());
        }
    }
}
