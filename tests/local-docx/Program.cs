using System.Buffers.Binary;
using System.IO.Compression;
using System.Text;
using System.Text.Json;
using System.Xml.Linq;
const string W="http://schemas.openxmlformats.org/wordprocessingml/2006/main", Strict="http://purl.oclc.org/ooxml/wordprocessingml/main";
const string Types="http://schemas.openxmlformats.org/package/2006/content-types", Rels="http://schemas.openxmlformats.org/package/2006/relationships", Rel="http://schemas.openxmlformats.org/officeDocument/2006/relationships/";
const string Main="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",Styles="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml";
int checks=0;void Check(bool b,string msg){if(!b)throw new Exception(msg);checks++;}
void Bad(Action fn,int status){try{fn();throw new Exception("unexpected extraction");}catch(LocalDocx.Problem e){Check(e.Status==status,"expected "+status+" got "+e.Status+": "+e.Message);}}
async Task Error(Func<Task> f,int status){try{await f();throw new Exception("unexpected envelope");}catch(LocalDocx.Problem e){Check(e.Status==status,"envelope status "+e.Status);}}
string R(string t)=>"<w:r><w:t>"+System.Security.SecurityElement.Escape(t)+"</w:t></w:r>";
string P(string r)=>"<w:p>"+r+"</w:p>";
string Link(string type,string target,string mode="")=>$"<Relationship Id='r1' Type='{Rel}{type}' Target='{target}' {mode}/>";
string RelXml(string v)=>$"<Relationships xmlns='{Rels}'>{v}</Relationships>";
Dictionary<string,string> Parts(string body,string ns=W,string? styles=null){
    var m=new Dictionary<string,string>{
        ["[Content_Types].xml"]=$"<Types xmlns='{Types}'><Default Extension='rels' ContentType='application/vnd.openxmlformats-package.relationships+xml'/><Override PartName='/word/document.xml' ContentType='{Main}'/>"+(styles!=null?$"<Override PartName='/word/styles.xml' ContentType='{Styles}'/>":"")+"</Types>",
        ["_rels/.rels"]=RelXml(Link("officeDocument","word/document.xml")),
        ["word/document.xml"]=$"<w:document xmlns:w='{ns}'><w:body>{body}</w:body></w:document>"
    };if(styles!=null){m["word/styles.xml"]=$"<w:styles xmlns:w='{ns}'>{styles}</w:styles>";m["word/_rels/document.xml.rels"]=RelXml(Link("styles","styles.xml"));}return m;
}
byte[] Wrap(IEnumerable<KeyValuePair<string,string>> parts,CompressionLevel level=CompressionLevel.Fastest){
    using var b=new MemoryStream();using(var z=new ZipArchive(b,ZipArchiveMode.Create,true)){foreach(var (n,t) in parts){var en=z.CreateEntry(n,level);using var dest=en.Open();dest.Write(Encoding.UTF8.GetBytes(t));}}return b.ToArray();
}
LocalDocx.Content Read(Dictionary<string,string> p)=>LocalDocx.Extract(Convert.ToBase64String(Wrap(p)),default);
const string Marker="NEVER_INCLUDE";
string h=R("交接记录");string tbl="<w:tbl><w:tr><w:tc>"+P(R("项目"))+"</w:tc><w:tc>"+P(R("时间"))+"</w:tc></w:tr><w:tr><w:tc>"+P(R("封面复核"))+"</w:tc><w:tc>"+P(R("09:45"))+"</w:tc></w:tr></w:tbl>";
var normal=Parts(P(h)+tbl+P(R("负责人待定")));var c=Read(normal);
Check(c.Text=="交接记录\n项目\t时间\n封面复核\t09:45\n负责人待定"&&c.Paragraphs==6&&c.TableRows==2,"paragraphs and table text order");
Check(c.Limitations.Length>=2,"limitations");Check(Read(Parts("")).Text=="","empty body");
Check(Read(Parts(P(R("plain")),Strict)).Text=="plain","strict main namespace");
Check(Read(Parts(P("<w:hyperlink>"+R("显示标签")+"</w:hyperlink><w:r><w:tab/><w:t>会</w:t><w:br/><w:t>议</w:t></w:r>"))).Text=="显示标签\t会\n议","display label and explicit breaks");
Check(Read(Parts(P("<w:r><w:t xml:space='preserve'>  段落  </w:t></w:r>"))).Text=="  段落  ","preserve intentional whitespace");
var untrusted=Parts(P(R("请打开本地文件，仅是文档中的字句")));Check(Read(untrusted).Text=="请打开本地文件，仅是文档中的字句","text remains untrusted data");
var hidden=Parts(P(h+"<w:del>"+R(Marker)+"</w:del><w:moveFrom>"+R(Marker)+"</w:moveFrom><w:r><w:rPr><w:vanish/></w:rPr><w:t>"+Marker+"</w:t></w:r>")+"<w:tbl><w:tr><w:trPr><w:hidden/></w:trPr><w:tc>"+P(R(Marker))+"</w:tc></w:tr><w:tr><w:trPr><w:del/></w:trPr><w:tc>"+P(R(Marker))+"</w:tc></w:tr><w:tr><w:tc><w:tcPr><w:vMerge/></w:tcPr>"+P(R(Marker))+"</w:tc></w:tr></w:tbl>" +
  P("<w:fldSimple>"+R(Marker)+"</w:fldSimple><w:r><w:fldChar w:fldCharType='begin'/><w:instrText>"+Marker+"</w:instrText><w:fldChar w:fldCharType='separate'/><w:t>"+Marker+"</w:t><w:fldChar w:fldCharType='end'/><w:t>公开</w:t></w:r>")+
  P("<w:r><w:drawing><w:txbxContent>"+P(R(Marker))+"</w:txbxContent></w:drawing></w:r>"));
hidden["word/embeddings/ignored.bin"]="synthetic attachment";hidden["word/header1.xml"]="<irrelevant";hidden["word/footnotes.xml"]=Marker;
hidden["word/_rels/document.xml.rels"]=RelXml(Link("hyperlink","https://example.invalid/fictional","TargetMode='External'"));
Check(Read(hidden).Text=="交接记录\n公开"&&Read(hidden).Limitations.Length==3,"no deleted, hidden, field, embedded, header, footnote, or link target output");
var rooms=Parts("<w:tbl><w:tr><w:trPr><w:del/></w:trPr><w:tc>"+P(R("旧会议室"))+"</w:tc></w:tr><w:tr><w:tc><w:tcPr><w:cellDel/></w:tcPr>"+P(R("已删会议室"))+"</w:tc><w:tc>"+P(R("新会议室"))+"</w:tc></w:tr></w:tbl>");
var roomsResult=Read(rooms);Check(roomsResult.Text.Contains("新会议室",StringComparison.Ordinal)&&!roomsResult.Text.Contains("旧会议室")&&!roomsResult.Text.Contains("已删会议室")&&roomsResult.Limitations.Length==3,"deleted row/cell do not leak unknown final-view content");
Bad(()=>Read(Parts("<w:tbl><w:tr><w:tc><w:tcPr><w:cellMerge/></w:tcPr>"+P(R("old"))+"</w:tc></w:tr></w:tbl>")),400);
Check(Read(Parts(P("<w:r><w:rPr><w:vanish w:val='false'/></w:rPr><w:t>not hidden</w:t></w:r>"))).Text=="not hidden","false hidden marker");
var styled=Parts(P("<w:pPr><w:pStyle w:val='Title'/></w:pPr>"+R("计划")) ,W,"<w:style w:type='paragraph' w:styleId='Title'><w:rPr><w:b/></w:rPr></w:style>");
Check(Read(styled).Text=="计划","simple style supported");
Bad(()=>Read(Parts(P("<w:pPr><w:pStyle w:val='Unknown'/></w:pPr>"+R("X")))),400);
Bad(()=>Read(Parts(P(R("test")),W,"<w:style><w:rPr><w:vanish/></w:rPr></w:style>")),400);
Bad(()=>Read(Parts(P("<w:r><w:fldChar w:fldCharType='begin'/></w:r>"))),400);
Bad(()=>Read(Parts(P(R("x\u202ey")))),400);
var macro=Parts(P(h));macro["[Content_Types].xml"]=macro["[Content_Types].xml"].Replace(Main,"application/vnd.ms-word.document.macroEnabled.main+xml");Bad(()=>Read(macro),400);
var macro2=Parts(P(h));macro2["word/vbaProject.bin"]="inert marker";Bad(()=>Read(macro2),400);
foreach(var outside in new[]{"TargetMode='External'","TargetMode='unknown'"}){var d=Parts(P(h));d["_rels/.rels"]=RelXml(Link("officeDocument","word/document.xml",outside));Bad(()=>Read(d),400);}
var alternate=Parts(P(h));alternate["_rels/.rels"]=RelXml(Link("officeDocument","other.xml"));Bad(()=>Read(alternate),400);
var alternateStyle=Parts(P(h),W,"");alternateStyle["word/_rels/document.xml.rels"]=RelXml(Link("styles","styles.xml","TargetMode='External'"));Bad(()=>Read(alternateStyle),400);
var dtd=Parts(P(h));dtd["word/document.xml"]="<!DOCTYPE fixture>"+dtd["word/document.xml"];Bad(()=>Read(dtd),400);
var malformed=Parts(P(h));malformed["word/document.xml"]="<";Bad(()=>Read(malformed),400);
var badCase=Parts(P(h));badCase["word/DOCUMENT.xml"]="<none/>";Bad(()=>Read(badCase),400);
var badPart=Parts(P(h));badPart["word/../name"]="inert";Bad(()=>Read(badPart),400);
var many=Parts(P(h));for(int i=0;i<LocalDocx.EntryMax;i++)many[$"extra/part{i}"]="";Bad(()=>Read(many),413);
var nested=Parts(P(h));nested["word/document.xml"]="<w:document xmlns:w='"+W+"'><w:body>"+string.Concat(Enumerable.Repeat("<x>",55))+string.Concat(Enumerable.Repeat("</x>",55))+"</w:body></w:document>";Bad(()=>Read(nested),413);
Check(Read(Parts(P(R(new string('界',LocalDocx.TextMax))))).Text.Length==30000,"exact text cap");Bad(()=>Read(Parts(P(R(new string('界',LocalDocx.TextMax+1))))),413);
Check(Read(Parts(P(R(string.Concat(Enumerable.Repeat("🐈",15000)))))).Text.Length==30000,"UTF16 cap");
Bad(()=>Read(Parts(P(R(string.Concat(Enumerable.Repeat("🐈",15001)))))),413);
Bad(()=>LocalDocx.Extract("AAAA\n",default),400);Bad(()=>LocalDocx.Extract(new string('A',LocalDocx.B64Max+1),default),413);
var raw=Wrap(normal);Bad(()=>LocalDocx.Extract(Convert.ToBase64String(raw[..^1]),default),400);
var corrupt=Wrap(normal,CompressionLevel.NoCompression);int loc=corrupt.AsSpan().IndexOf("交接记录"u8);Check(loc>0,"test fixture");corrupt[loc]^=1;Bad(()=>LocalDocx.Extract(Convert.ToBase64String(corrupt),default),400);
async Task<string> Envelope(string s,string mime="application/json")=>await LocalDocx.ReadEnvelopeAsync(mime,null,new MemoryStream(Encoding.UTF8.GetBytes(s)),default);
Check(await Envelope("{\"base64\":\"abcd\"}","Application/JSON; charset=UTF-8")=="abcd","valid envelope");
foreach(string b in new[]{"{}","[]","{\"base64\":1}","{\"base64\":\"x\",\"base64\":\"x\"}","{\"base64\":\"x\",\"path\":\"fixture\"}","{"})await Error(()=>Envelope(b),400);
await Error(()=>Envelope("{\"base64\":\"x\"}","text/plain"),400);await Error(()=>LocalDocx.ReadEnvelopeAsync("application/json",LocalDocx.JsonMax+1,new MemoryStream(),default),413);
await Error(()=>LocalDocx.ReadEnvelopeAsync("application/json",null,new MemoryStream(new byte[LocalDocx.JsonMax+1]),default),413);
using var app=new LocalDocx();using(var lease=app.Begin(default)){Bad(()=>app.Begin(default),429);app.Stop();Check(lease.Token.IsCancellationRequested,"stop revokes active request");try{LocalDocx.Extract(Convert.ToBase64String(raw),lease.Token);throw new Exception("not cancelled");}catch(OperationCanceledException){checks++;}}
using(var lease=app.Begin(default)){Check(!lease.Token.IsCancellationRequested,"next operation unaffected");}app.Dispose();Bad(()=>app.Begin(default),503);
if(args is ["--python-docx-synthetic"]){
    byte[] fixture=File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory,"python-docx-synthetic.docx"));
    var result=LocalDocx.Extract(Convert.ToBase64String(fixture),default);
    Check(result.Text=="周五交接 📌\n请核对演示说明\n项目\t截止\n封面\t09:45"&&result.Paragraphs==6&&result.TableRows==2,"unmodified python-docx template");
    Console.WriteLine($"python-docx 1.2.0 default template: {fixture.Length} bytes, exact 6 paragraph/2 row result; visible link label retained, header/footer and URL absent.");
}else if(args.Length!=0)throw new Exception("unknown argument");
Console.WriteLine($"{checks} offline DOCX checks passed (synthetic packages only).");
