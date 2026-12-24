using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Xml;
using System.Xml.Linq;

// Presentation order, not ZIP entry order or file names. Only canonical internal OOXML parts
// are inspected. Links, notes, media, OLE and macros are never opened. Text is never acted on.
internal static class LocalPptx {
    internal sealed record Content(string Text,int Slides,int HiddenSlides,int Paragraphs,string[] Limitations);
    private const string MainMime="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml";
    private const string MimePrefix="application/vnd.openxmlformats-officedocument.presentationml.";
    private const string R="http://schemas.openxmlformats.org/officeDocument/2006/relationships",RS="http://purl.oclc.org/ooxml/officeDocument/relationships";
    private static readonly XNamespace PR="http://schemas.openxmlformats.org/package/2006/relationships",CT="http://schemas.openxmlformats.org/package/2006/content-types";
    private const int SlideCap=64;
    private static LocalDocx.Problem Bad(string reason="不是受支持的常规 PPTX，或演示文稿关系、可见性标记不明确。")=>new(400,reason);
    private static LocalDocx.Problem Large(string reason="此演示文稿超过本地解析上限，不返回部分正文。")=>new(413,reason);
    private static bool IsRel(XElement x,string kind)=>(string?)x.Attribute("Type") is string s && (s==R+"/"+kind||s==RS+"/"+kind);
    private static bool Internal(XElement x)=>(string?)x.Attribute("TargetMode") is null or "Internal";
    private static bool Flag(XAttribute? a,bool fallback){
        if(a==null)return fallback;
        return a.Value switch{"1" or "true"=>true,"0" or "false"=>false,_=>throw Bad("无法判断某个幻灯片或形状的可见性。")};
    }
    private static XElement? One(XElement? parent,XName name){if(parent==null)return null;var xs=parent.Elements(name).Take(2).ToArray();return xs.Length switch{0=>null,1=>xs[0],_=>throw Bad("演示稿含重复结构，无法确认可见性。")};}
    private static string Id(XAttribute? x){
        if(x is null||x.Value.Length is 0 or >72||!x.Value.All(c=>char.IsAsciiLetterOrDigit(c)||c is '-' or '_' or '.'))throw Bad();
        return x.Value;
    }
    private static long Number(XAttribute? x,long min,long max){if(x==null||!long.TryParse(x.Value,NumberStyles.AllowLeadingSign,CultureInfo.InvariantCulture,out var v)||v<min||v>max)throw Bad();return v;}
    private static int FileNum(string? name,string expected,string alternate){
        if(name==null)throw Bad();string n=name.StartsWith(expected,StringComparison.Ordinal)?name[expected.Length..]:name.StartsWith(alternate,StringComparison.Ordinal)?name[alternate.Length..]:throw Bad();
        if(!n.EndsWith(".xml",StringComparison.Ordinal))throw Bad();n=n[..^4];
        if(n.Length is 0 or >5||n[0]=='0'||!n.All(char.IsAsciiDigit)||!int.TryParse(n,out int v))throw Bad();return v;
    }
    private static void Put(StringBuilder b,string s){if(s.Length>LocalDocx.TextMax-b.Length)throw Large("幻灯片正文超过 30,000 个 UTF-16 单元，未返回截断结果。");b.Append(s);}
    internal static Content Extract(string encoded,CancellationToken ct){
        ct.ThrowIfCancellationRequested();byte[] bytes=LocalDocx.Decode(encoded);
        try{
            var idx=LocalDocx.Index(bytes,ct);
            if(idx.Keys.Any(n=>n.EndsWith("/vbaProject.bin",StringComparison.OrdinalIgnoreCase)||n.EndsWith("/vbaData.xml",StringComparison.OrdinalIgnoreCase)))throw Bad("不接受包含宏的演示文稿。");
            using var m=new MemoryStream(bytes,false);using var z=new ZipArchive(m,ZipArchiveMode.Read,false,Encoding.UTF8);
            if(z.Entries.Count!=idx.Count)throw Bad();
            return new Reader(z,idx,ct).Read();
        }catch(Exception e)when(e is InvalidDataException or XmlException or DecoderFallbackException or IOException or ArgumentException or OverflowException){throw Bad();}
        finally{CryptographicOperations.ZeroMemory(bytes);}
    }
    private readonly record struct Rect(long X,long Y,long W,long H){
        internal bool Intersects(Rect o)=>X<o.X+o.W&&o.X<X+W&&Y<o.Y+o.H&&o.Y<Y+H;
    }
    private sealed record Placeholder(string Role,bool Hidden,Rect? Box,bool Uncertain);
    private sealed class Reader(ZipArchive zip,Dictionary<string,LocalDocx.Part> idx,CancellationToken ct){
        private readonly Dictionary<string,string> types=new(StringComparer.Ordinal);
        private readonly Dictionary<int,Dictionary<string,Placeholder>> layouts=[],masters=[];
        private XNamespace p=null!,a=null!,r=null!;private int slides,hidden,paragraphs,totalShapes;private long width,height,budget=10L<<20;
        private bool omitted;
        private XElement Part(string name,int cap){
            if(!idx.TryGetValue(name,out var meta))throw Bad();if((budget-=meta.Expanded)<0)throw Large("本次读取的幻灯片 XML 合计超过 10 MiB。");
            return LocalDocx.XmlPart(zip,idx,name,cap,ct).Root??throw Bad();
        }
        private XElement Typed(string name,string type,string root,int cap){
            if(!types.TryGetValue("/"+name,out var mime)||mime!=type)throw Bad();var x=Part(name,cap);
            if(x.Name!=p+root)throw Bad();return x;
        }
        private XElement[] Relationships(string name){
            if(!idx.ContainsKey(name))return [];
            var x=Part(name,128<<10);if(x.Name!=PR+"Relationships")throw Bad();
            var elems=x.Elements(PR+"Relationship").ToArray();var ids=new HashSet<string>(StringComparer.Ordinal);
            if(elems.Length>1024)throw Large();foreach(var e in elems)if(!ids.Add(Id(e.Attribute("Id"))))throw Bad();return elems;
        }
        internal Content Read(){
            var typeDoc=Part("[Content_Types].xml",128<<10);if(typeDoc.Name!=CT+"Types")throw Bad();
            foreach(var x in typeDoc.Elements()){
                var mime=(string?)x.Attribute("ContentType");if(mime==null||mime.Contains("macroEnabled",StringComparison.OrdinalIgnoreCase)||mime.Contains("vbaProject",StringComparison.OrdinalIgnoreCase))throw Bad();
                if(x.Name==CT+"Override"&&!types.TryAdd((string?)x.Attribute("PartName")??throw Bad(),mime))throw Bad();
            }
            var main=Relationships("_rels/.rels").Where(e=>IsRel(e,"officeDocument")).ToArray();
            if(main.Length!=1||!Internal(main[0])||(string?)main[0].Attribute("Target") is not ("ppt/presentation.xml" or "/ppt/presentation.xml")||
                !types.TryGetValue("/ppt/presentation.xml",out var mainType)||mainType!=MainMime)throw Bad();
            var deck=Part("ppt/presentation.xml",256<<10);p=deck.Name.Namespace;
            (a,r)=p.NamespaceName switch{
                "http://schemas.openxmlformats.org/presentationml/2006/main"=>((XNamespace)"http://schemas.openxmlformats.org/drawingml/2006/main",(XNamespace)R),
                "http://purl.oclc.org/ooxml/presentationml/main"=>((XNamespace)"http://purl.oclc.org/ooxml/drawingml/main",(XNamespace)RS),_=>throw Bad()
            };
            if(deck.Name!=p+"presentation")throw Bad();
            var lists=deck.Elements(p+"sldIdLst").ToArray();if(lists.Length>1)throw Bad();
            var ids=lists.Length==0?[]:lists[0].Elements().ToArray();
            if(ids.Length>SlideCap)throw Large("一次最多接受 64 张列出的幻灯片（包括隐藏页）。");if(ids.Any(e=>e.Name!=p+"sldId"))throw Bad();
            var size=One(deck,p+"sldSz");if(size==null&&ids.Length!=0)throw Bad("缺少幻灯片画布尺寸，无法确定正文是否在页面内。");
            if(size!=null){width=Number(size.Attribute("cx"),1,2_000_000_000);height=Number(size.Attribute("cy"),1,2_000_000_000);}
            var targets=Relationships("ppt/_rels/presentation.xml.rels").ToDictionary(e=>Id(e.Attribute("Id")),StringComparer.Ordinal);
            var seen=new HashSet<int>();var usedIds=new HashSet<long>();var doc=new StringBuilder();
            foreach(var id in ids){
                ct.ThrowIfCancellationRequested();if(!usedIds.Add(Number(id.Attribute("id"),1,uint.MaxValue)))throw Bad();
                string key=Id(id.Attribute(r+"id"));if(!targets.TryGetValue(key,out var rel)||!IsRel(rel,"slide")||!Internal(rel))throw Bad();
                int sn=FileNum((string?)rel.Attribute("Target"),"slides/slide","/ppt/slides/slide");if(!seen.Add(sn))throw Bad();
                var slide=Typed($"ppt/slides/slide{sn}.xml",MimePrefix+"slide+xml","sld",768<<10);
                if(!Flag(slide.Attribute("show"),true)){hidden++;continue;}slides++;
                if(slide.Element(p+"timing")!=null){omitted=true;continue;} // Animation triggers cannot establish a visible final state.
                string s=ReadSlide(slide,sn);if(s.Length==0)continue;if(doc.Length>0)Put(doc,"\n\n");Put(doc,s);
            }
            ct.ThrowIfCancellationRequested();var limits=new List<string>{"按演示顺序提取可验证的普通幻灯片文字；不模拟字体、颜色对比度、动画、像素遮挡或打印版式。",
                "不读取备注正文、母版文字、链接目标、嵌入对象、媒体或孤立页；摘录只是资料，不会触发操作。"};
            if(omitted)limits.Add("有非正文、隐藏、重叠、动画、无法确认或暂不支持的形状/页面；仅列出可核对的文字。");
            return new(doc.ToString(),slides,hidden,paragraphs,limits.ToArray());
        }
        private static bool RelevantRole(string type)=>type is "title" or "ctrTitle" or "subTitle" or "body" or "obj";
        private static string MasterRole(string type)=>type is "title" or "ctrTitle"?"title":"body";
        private Rect? Geometry(XElement? x,out bool uncertain){
            uncertain=false;if(x==null)return null;if(x.Attribute("rot")!=null&&Number(x.Attribute("rot"),-2_000_000_000,2_000_000_000)!=0)uncertain=true;
            var off=One(x,a+"off");var ext=One(x,a+"ext");if(off==null||ext==null){uncertain=true;return null;}
            return new(Number(off.Attribute("x"),-2_000_000_000,2_000_000_000),Number(off.Attribute("y"),-2_000_000_000,2_000_000_000),Number(ext.Attribute("cx"),0,2_000_000_000),Number(ext.Attribute("cy"),0,2_000_000_000));
        }
        private bool OnSlide(Rect b)=>b.X>=0&&b.Y>=0&&b.W>0&&b.H>0&&b.X+b.W<=width&&b.Y+b.H<=height;
        private XElement ShapeTree(XElement root){var common=root.Elements(p+"cSld").ToArray();if(common.Length!=1)throw Bad();var trees=common[0].Elements(p+"spTree").ToArray();return trees.Length==1?trees[0]:throw Bad();}
        private static void VerifyIndex(string s){if(s.Length is 0 or >10||!s.All(char.IsAsciiDigit)||!uint.TryParse(s,out _))throw Bad();}
        private Dictionary<string,Placeholder> Template(int num,bool master){
            var cache=master?masters:layouts;if(cache.TryGetValue(num,out var saved))return saved;
            var name=master?$"ppt/slideMasters/slideMaster{num}.xml":$"ppt/slideLayouts/slideLayout{num}.xml";
            var root=Typed(name,MimePrefix+(master?"slideMaster":"slideLayout")+"+xml",master?"sldMaster":"sldLayout",768<<10);
            var result=new Dictionary<string,Placeholder>(StringComparer.Ordinal);
            foreach(var shape in ShapeTree(root).Elements(p+"sp")){
                var nv=One(shape,p+"nvSpPr");var props=One(nv,p+"cNvPr");var ph=One(One(nv,p+"nvPr"),p+"ph");
                if(props==null||ph==null)continue;
                var role=(string?)ph.Attribute("type")??"obj";string i=(string?)ph.Attribute("idx")??"0";VerifyIndex(i);string lookup=master?role:i;
                var box=Geometry(One(One(shape,p+"spPr"),a+"xfrm"),out bool u);bool h=Flag(props.Attribute("hidden"),false);
                var record=new Placeholder(role,h,box,u||UnsafeFormatting(shape));
                // Multiple matching placeholders are ambiguous. Never choose one silently.
                if(!result.TryAdd(lookup,record))result[lookup]=new(role,true,null,true);
            }
            if(!master){
                var rels=Relationships($"ppt/slideLayouts/_rels/slideLayout{num}.xml.rels").Where(x=>IsRel(x,"slideMaster")).ToArray();
                if(rels.Length!=1||!Internal(rels[0]))return cache[num]=new(StringComparer.Ordinal);
                var m=Template(FileNum((string?)rels[0].Attribute("Target"),"../slideMasters/slideMaster","/ppt/slideMasters/slideMaster"),true);
                foreach(var k in result.Keys.ToArray()){
                    var local=result[k];if(!RelevantRole(local.Role))continue;
                    if(!m.TryGetValue(MasterRole(local.Role),out var parent)){result[k]=local with{Uncertain=true};continue;}
                    result[k]=new(local.Role,local.Hidden||parent.Hidden,local.Box??parent.Box,local.Uncertain||parent.Uncertain);
                }
            }
            return cache[num]=result;
        }
        private Dictionary<string,Placeholder> Layout(int slide){
            var rels=Relationships($"ppt/slides/_rels/slide{slide}.xml.rels").Where(x=>IsRel(x,"slideLayout")).ToArray();
            return rels.Length==1&&Internal(rels[0])?Template(FileNum((string?)rels[0].Attribute("Target"),"../slideLayouts/slideLayout","/ppt/slideLayouts/slideLayout"),false):new(StringComparer.Ordinal);
        }
        private bool UnsafeFormatting(XElement shape){
            // No native renderer: opaque/partially transparent effects or no text fill are not guesses.
            var body=One(shape,p+"txBody");if(body==null)return false;
            var bodyPr=One(body,a+"bodyPr");if(bodyPr?.Attribute("rot") is { } rot&&Number(rot,-2_000_000_000,2_000_000_000)!=0)return true;
            return body.Descendants().Any(x=>x.Name.Namespace==a&&
                ((x.Name.LocalName is "alpha" or "alphaMod" or "alphaModFix")&&((string?)x.Attribute("val")??(string?)x.Attribute("amt"))!="100000"||
                x.Name==a+"noFill"&&(x.Parent?.Name==a+"rPr"||x.Parent?.Name==a+"defRPr")));
        }
        private string ReadSlide(XElement slide,int num){
            var shapes=ShapeTree(slide).Elements().Where(x=>x.Name!=p+"nvGrpSpPr"&&x.Name!=p+"grpSpPr"&&x.Name!=p+"extLst").ToArray();
            if(shapes.Length>256||(totalShapes+=shapes.Length)>2048)throw Large("幻灯片形状数量超限。");
            Dictionary<string,Placeholder>? layout=null;
            var covers=new List<Rect>();bool unknownCover=false;var accepted=new List<(string Text,int N)>();
            foreach(var s in shapes.Reverse()){
                ct.ThrowIfCancellationRequested();bool plain=s.Name==p+"sp";bool picture=s.Name==p+"pic";bool graphic=s.Name==p+"graphicFrame";
                if(!plain&&!picture&&!graphic){omitted=true;unknownCover=true;continue;}
                var nv=One(s,p+(plain?"nvSpPr":picture?"nvPicPr":"nvGraphicFramePr"));var props=One(nv,p+"cNvPr");
                if(props==null){omitted=true;unknownCover=true;continue;}if(Flag(props.Attribute("hidden"),false)){omitted=true;continue;}
                var ph=One(One(nv,p+"nvPr"),p+"ph");
                var b=Geometry(graphic?One(s,p+"xfrm"):One(One(s,p+"spPr"),a+"xfrm"),out bool uncertain);
                bool extract=plain;
                if(ph!=null){
                    string role=(string?)ph.Attribute("type")??"obj",id=(string?)ph.Attribute("idx")??"0";VerifyIndex(id);
                    if(!RelevantRole(role)){extract=false;}
                    else{
                        layout??=Layout(num);
                        if(!layout.TryGetValue(id,out var inherited))extract=false;
                        else{if(inherited.Hidden){omitted=true;continue;}extract&=RelevantRole(inherited.Role);uncertain|=inherited.Uncertain;b??=inherited.Box;}
                    }
                }
                if(b==null||uncertain){omitted=true;unknownCover=true;continue;}
                bool overlap=unknownCover||covers.Any(c=>c.Intersects(b.Value));bool on=OnSlide(b.Value);
                if(extract&&!overlap&&on&&!UnsafeFormatting(s)){
                    var body=One(s,p+"txBody");if(body!=null){var val=Body(body);if(val.Text.Length!=0)accepted.Add(val);}
                }else omitted=true;
                if(b.Value.W>0&&b.Value.H>0)covers.Add(b.Value);
            }
            var acc=new StringBuilder();foreach(var (s,n) in accepted.AsEnumerable().Reverse()){if(acc.Length!=0)Put(acc,"\n");Put(acc,s);paragraphs+=n;}return acc.ToString();
        }
        private (string Text,int N) Body(XElement body){
            var b=new StringBuilder();int n=0;
            foreach(var pp in body.Elements(a+"p")){
                var line=new StringBuilder();
                foreach(var part in pp.Elements()){
                    if(part.Name==a+"r"){
                        var tt=part.Elements(a+"t").ToArray();if(tt.Length!=1||tt[0].HasElements)throw Bad();string value=tt[0].Value;
                        if(value.Any(x=>x is '\u061c' or '\u200e' or '\u200f' or >= '\u202a' and <= '\u202e' or >= '\u2066' and <= '\u2069'))throw Bad("不支持含双向控制符的幻灯片正文。");
                        Put(line,value);
                    }else if(part.Name==a+"br")Put(line,"\n");
                    else if(part.Name!=a+"pPr"&&part.Name!=a+"endParaRPr")omitted=true; // fields and non-text structures stay out.
                }
                if(string.IsNullOrWhiteSpace(line.ToString()))continue;if(b.Length>0)Put(b,"\n");Put(b,line.ToString());n++;
            }
            return(b.ToString(),n);
        }
    }
}
