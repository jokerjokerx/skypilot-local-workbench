using System.IO.Compression;
using System.Text;
int checks=0;void Check(bool b,string msg){if(!b)throw new Exception(msg);checks++;}
void Bad(Action act,int code){try{act();throw new Exception("should refuse");}catch(LocalDocx.Problem e){Check(e.Status==code,e.Message+" != "+code);}}
const string P="http://schemas.openxmlformats.org/presentationml/2006/main",A="http://schemas.openxmlformats.org/drawingml/2006/main",R="http://schemas.openxmlformats.org/officeDocument/2006/relationships",K="http://schemas.openxmlformats.org/package/2006/relationships",C="http://schemas.openxmlformats.org/package/2006/content-types";
const string Main="application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",Sld="application/vnd.openxmlformats-officedocument.presentationml.slide+xml";
string XmlSlide(string shapes,string extra="",string show="1")=>$"<p:sld xmlns:p='{P}' xmlns:a='{A}' xmlns:r='{R}' show='{show}'><p:cSld><p:spTree><p:nvGrpSpPr/><p:grpSpPr/>{shapes}</p:spTree></p:cSld>{extra}</p:sld>";
string Shape(string txt,string nv="",string ph="",string geom="<a:xfrm><a:off x='10' y='10'/><a:ext cx='20000' cy='5000'/></a:xfrm>")=>$"<p:sp><p:nvSpPr><p:cNvPr id='11' name='Box' {nv}/><p:cNvSpPr txBox='1'/><p:nvPr>{ph}</p:nvPr></p:nvSpPr><p:spPr>{geom}</p:spPr><p:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{System.Security.SecurityElement.Escape(txt)}</a:t></a:r></a:p></p:txBody></p:sp>";
string Rel(string id,string kind,string target,string opt="")=>$"<Relationship Id='{id}' Type='{R}/{kind}' Target='{target}' {opt}/>";
string Rels(string xml)=>$"<Relationships xmlns='{K}'>{xml}</Relationships>";
Dictionary<string,string> Base(){
    string[] nums=["2","1","3"];
    var d=new Dictionary<string,string>{
        ["[Content_Types].xml"]=$"<Types xmlns='{C}'><Override PartName='/ppt/presentation.xml' ContentType='{Main}'/>"+string.Concat(new[]{"1","2","3","4"}.Select(n=>$"<Override PartName='/ppt/slides/slide{n}.xml' ContentType='{Sld}'/>"))+"</Types>",
        ["_rels/.rels"]=Rels(Rel("root","officeDocument","ppt/presentation.xml")),
        ["ppt/presentation.xml"]=$"<p:presentation xmlns:p='{P}' xmlns:r='{R}'><p:sldIdLst>"+string.Concat(nums.Select(n=>$"<p:sldId id='26{n}' r:id='r{n}'/>"))+"</p:sldIdLst><p:sldSz cx='9144000' cy='6858000'/></p:presentation>",
        ["ppt/_rels/presentation.xml.rels"]=Rels(string.Concat(new[]{"1","2","3"}.Select(n=>Rel("r"+n,"slide","slides/slide"+n+".xml")))),
        ["ppt/slides/slide1.xml"]=XmlSlide(Shape("第一张物理页")),
        ["ppt/slides/slide2.xml"]=XmlSlide(Shape("排在最前 📌")+Shape("不应有隐藏形状","hidden='1'")+Shape("非正文页脚","","<p:ph type='ftr' idx='88'/>","<a:xfrm><a:off x='0' y='6000000'/><a:ext cx='100000' cy='5000'/></a:xfrm>")),
        ["ppt/slides/slide3.xml"]=XmlSlide(Shape("隐藏备用页"),show:"0"),
        ["ppt/slides/slide4.xml"]="<unreferenced-orphan",
        ["ppt/notesSlides/notesSlide1.xml"]="<unreadable-orphan-notes",
        ["ppt/media/image1.png"]="not read as a picture"
    };return d;
}
byte[] Wrap(Dictionary<string,string> dict){
    using var ms=new MemoryStream();using(var zip=new ZipArchive(ms,ZipArchiveMode.Create,true)){foreach(var(k,v)in dict){using var f=zip.CreateEntry(k,CompressionLevel.Fastest).Open();f.Write(Encoding.UTF8.GetBytes(v));}}return ms.ToArray();
}
LocalPptx.Content Read(Dictionary<string,string> dict)=>LocalPptx.Extract(Convert.ToBase64String(Wrap(dict)),default);
var first=Read(Base());Check(first.Text=="排在最前 📌\n\n第一张物理页"&&first.Slides==2&&first.HiddenSlides==1&&first.Paragraphs==2,"relationship order excludes hidden/orphan/notes/footers");
Check(first.Limitations.Length>=2,"limitations");
var duplicate=Base();duplicate["ppt/presentation.xml"]=duplicate["ppt/presentation.xml"].Replace("r:id='r1'","r:id='r2'");Bad(()=>Read(duplicate),400);
var duplicateIds=Base();duplicateIds["ppt/_rels/presentation.xml.rels"]=Rels(Rel("r1","slide","slides/slide1.xml")+Rel("r1","slide","slides/slide2.xml"));Bad(()=>Read(duplicateIds),400);
var sameTarget=Base();sameTarget["ppt/_rels/presentation.xml.rels"]=sameTarget["ppt/_rels/presentation.xml.rels"].Replace("slides/slide1.xml","slides/slide2.xml");Bad(()=>Read(sameTarget),400);
var many=Base();many["ppt/presentation.xml"]=many["ppt/presentation.xml"].Replace("</p:sldIdLst>",string.Concat(Enumerable.Range(10,65).Select(i=>$"<p:sldId id='{300+i}' r:id='r{i}'/>"))+"</p:sldIdLst>");Bad(()=>Read(many),413);
var outside=Base();outside["ppt/_rels/presentation.xml.rels"]=outside["ppt/_rels/presentation.xml.rels"].Replace("Target='slides/slide1.xml'","Target='https://example.invalid/demo' TargetMode='External'");Bad(()=>Read(outside),400);
var path=Base();path["ppt/_rels/presentation.xml.rels"]=path["ppt/_rels/presentation.xml.rels"].Replace("slides/slide1.xml","../notesSlides/notesSlide1.xml");Bad(()=>Read(path),400);
var macro=Base();macro["ppt/vbaProject.bin"]="inert";Bad(()=>Read(macro),400);
var complex=Base();complex["ppt/slides/slide1.xml"]=XmlSlide(Shape("动画条件内容"),"<p:timing/>");var timing=Read(complex);Check(!timing.Text.Contains("动画条件内容")&&timing.Limitations.Length>=3,"animated unknown omitted");
var unknown=Base();unknown["ppt/slides/slide1.xml"]=XmlSlide("<p:grpSp>"+Shape("分组内部未展开")+"</p:grpSp><p:graphicFrame><p:txBody>嵌入图表标题</p:txBody></p:graphicFrame>"+Shape("明文"));
var unm=Read(unknown);Check(unm.Text.EndsWith("明文")&&!unm.Text.Contains("嵌入图表标题")&&!unm.Text.Contains("未展开"),"complex never recursed blindly");
var off=Base();off["ppt/slides/slide1.xml"]=XmlSlide(Shape("off the edge",geom:"<a:xfrm><a:off x='99999999' y='4'/><a:ext cx='100' cy='100'/></a:xfrm>"));Check(!Read(off).Text.Contains("off the edge"),"explicit off-slide rectangle");
var badVis=Base();badVis["ppt/slides/slide1.xml"]=XmlSlide(Shape("condition"),show:"unknown");Bad(()=>Read(badVis),400);
var fakeType=Base();fakeType["[Content_Types].xml"]=fakeType["[Content_Types].xml"].Replace(Main,"application/xml");Bad(()=>Read(fakeType),400);
var cap=Base();cap["ppt/slides/slide1.xml"]=XmlSlide(Shape(new string('界',30001)));Bad(()=>Read(cap),413);
var allHidden=Base();allHidden["ppt/slides/slide1.xml"]=XmlSlide("",show:"false");allHidden["ppt/slides/slide2.xml"]=XmlSlide("",show:"false");var hidden=Read(allHidden);Check(hidden.Text==""&&hidden.Slides==0&&hidden.HiddenSlides==3,"all hidden");
var bidi=Base();bidi["ppt/slides/slide1.xml"]=XmlSlide(Shape("x\u202ey"));Bad(()=>Read(bidi),400);
var metadata=Base();metadata["ppt/slides/slide1.xml"]="<!DOCTYPE demo>"+metadata["ppt/slides/slide1.xml"];Bad(()=>Read(metadata),400);
try{using var cancelled=new CancellationTokenSource();cancelled.Cancel();LocalPptx.Extract(Convert.ToBase64String(Wrap(Base())),cancelled.Token);throw new Exception("not cancelled");}catch(OperationCanceledException){checks++;}
using(var slot=new LocalDocx())using(var op=slot.Begin(default)){Bad(()=>slot.Begin(default),429);slot.Stop();Check(op.Token.IsCancellationRequested,"shared stop/lease");}
var mask=Base();mask["ppt/slides/slide1.xml"]=XmlSlide(Shape("已被盖住的旧版")+Shape("公开新版"));
var coverResult=Read(mask);Check(coverResult.Text.EndsWith("公开新版")&&!coverResult.Text.Contains("已被盖住的旧版"),"later overlapping shape hides earlier content");
var unknownCover=Base();unknownCover["ppt/slides/slide1.xml"]=XmlSlide(Shape("不确定请勿泄露")+"<p:graphicFrame/>");
Check(!Read(unknownCover).Text.Contains("不确定请勿泄露"),"undetermined front object suppresses earlier candidate");
var alpha=Base();alpha["ppt/slides/slide1.xml"]=XmlSlide(Shape("透明字").Replace("<a:r>","<a:r><a:rPr><a:solidFill><a:srgbClr val='FFFFFF'><a:alpha val='0'/></a:srgbClr></a:solidFill></a:rPr>"));Check(!Read(alpha).Text.Contains("透明字"),"explicit zero alpha never returns content");
var ambiguous=Base();ambiguous["ppt/slides/slide1.xml"]=XmlSlide(Shape("不要猜").Replace("<p:cNvSpPr","<p:cNvPr hidden='1'/><p:cNvSpPr"));Bad(()=>Read(ambiguous),400);
Dictionary<string,string> Inherited(string role,string flags){
    var d=Base();d["ppt/slides/slide1.xml"]=XmlSlide(Shape("不应暴露","","<p:ph idx='1'/>"));
    d["[Content_Types].xml"]=d["[Content_Types].xml"].Replace("</Types>","<Override PartName='/ppt/slideLayouts/slideLayout1.xml' ContentType='application/vnd.openxmlformats-officedocument.presentationml.slideLayout+xml'/><Override PartName='/ppt/slideMasters/slideMaster1.xml' ContentType='application/vnd.openxmlformats-officedocument.presentationml.slideMaster+xml'/></Types>");
    d["ppt/slides/_rels/slide1.xml.rels"]=Rels(Rel("layout","slideLayout","../slideLayouts/slideLayout1.xml"));
    d["ppt/slideLayouts/_rels/slideLayout1.xml.rels"]=Rels(Rel("master","slideMaster","../slideMasters/slideMaster1.xml"));
    d["ppt/slideLayouts/slideLayout1.xml"]=XmlSlide(Shape("布局上的说明","","<p:ph idx='1' type='"+role+"'/>")).Replace("p:sld ","p:sldLayout ").Replace("</p:sld>","</p:sldLayout>");
    d["ppt/slideMasters/slideMaster1.xml"]=XmlSlide(Shape("母版正文",flags,"<p:ph type='body'/>")).Replace("p:sld ","p:sldMaster ").Replace("</p:sld>","</p:sldMaster>");return d;
}
var inheritedFooter=Read(Inherited("ftr",""));Check(!inheritedFooter.Text.Contains("不应暴露")&&!inheritedFooter.Text.Contains("布局上的说明")&&!inheritedFooter.Text.Contains("母版正文"),"footer role resolved via layout; templates' text never projected");
var inheritedHidden=Read(Inherited("obj","hidden='true'"));Check(!inheritedHidden.Text.Contains("不应暴露"),"master visibility inherited conservatively");
var capExact=Base();capExact["ppt/slides/slide2.xml"]=XmlSlide("");capExact["ppt/slides/slide1.xml"]=XmlSlide(Shape(new string('a',30000)));Check(Read(capExact).Text.Length==30000,"exact 30k");
var zeros=Base();zeros["ppt/slides/slide1.xml"]=XmlSlide(Shape("zero-offset",geom:"<a:xfrm><a:off x='5' y='5'/><a:ext cx='0' cy='100'/></a:xfrm>"));Check(!Read(zeros).Text.Contains("zero-offset"),"explicit zero width omitted");
var several=Base();string geom1="<a:xfrm><a:off x='200' y='50000'/><a:ext cx='1000' cy='1000'/></a:xfrm>",
    geom2="<a:xfrm><a:off x='200' y='200'/><a:ext cx='1000' cy='1000'/></a:xfrm>";
several["ppt/slides/slide1.xml"]=XmlSlide(Shape("原生顺序先",geom:geom1).Replace("</a:p>","<a:br/><a:r><a:t>同段换行</a:t></a:r></a:p>")+
    Shape("原生顺序后",geom:geom2).Replace("</p:txBody>","<a:p><a:r><a:t>后一段</a:t></a:r></a:p></p:txBody>"));
var ordered=Read(several);Check(ordered.Text.EndsWith("原生顺序先\n同段换行\n原生顺序后\n后一段",StringComparison.Ordinal)&&ordered.Paragraphs==4,
    "multiple text boxes/multiple paragraphs/explicit break preserve shape tree, not guessed x/y reading order");
byte[] publicSample=File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory,"synthetic-weekly-handoff.pptx"));
Check(publicSample.Length==14805&&Convert.ToHexStringLower(System.Security.Cryptography.SHA256.HashData(publicSample))=="be9c285985c44d0c238e38ffb9c3a2fa5901d24e57f841ceca0afd66d60362ac","curated public fixture immutable");
var sampleResult=LocalPptx.Extract(Convert.ToBase64String(publicSample),default);
Check(sampleResult.Text=="本周待办\n周五上午核对封面。\n周一整理交班记录。\n\n本周交班记录\n蓝色便签只作演示。"&&sampleResult.Slides==2&&sampleResult.HiddenSlides==1&&sampleResult.Paragraphs==5,"curated fixture differs");
Console.WriteLine("Curated 14,805-byte public sample: exact text, 2 visible + 1 hidden, 5 paragraphs; SHA-256 pinned.");
if(args is ["--python-pptx-synthetic"]){
    byte[] v=File.ReadAllBytes(Path.Combine(AppContext.BaseDirectory,"python-pptx-synthetic.pptx"));
    var c=LocalPptx.Extract(Convert.ToBase64String(v),default);
    string expected="决定与待办\n下周五核对封面\n查阅排期\n\n周会简报 📌\n不要把备注当正文";
    Check(c.Text==expected&&c.Slides==2&&c.HiddenSlides==1&&c.Paragraphs==5,"python-pptx default template exact order/content; actual:"+c.Text);
    Console.WriteLine($"python-pptx 1.0.2 standard template, {v.Length} bytes: 2 visible, 1 hidden, 5 paragraphs; date/URL/notes/hidden shape not in output.");
}else if(args.Length!=0)throw new Exception("unknown fixture");
Console.WriteLine($"{checks} synthetic PPTX checks passed.");
