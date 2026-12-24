"""Make SkyPilot's fictional, template-free PPTX demo in a new path (stdlib only).
All XML, the empty layout/theme, and example sentences are authored here. Do not
substitute a user's deck or an Office/python-pptx template. No input files or network.
"""
import argparse
from pathlib import Path
from xml.sax.saxutils import escape
from zipfile import ZipFile,ZipInfo,ZIP_STORED
P='http://schemas.openxmlformats.org/presentationml/2006/main'
A='http://schemas.openxmlformats.org/drawingml/2006/main'
R='http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PK='http://schemas.openxmlformats.org/package/2006/relationships'
CT='http://schemas.openxmlformats.org/package/2006/content-types'
M='application/vnd.openxmlformats-officedocument.presentationml.'
NS=f'xmlns:p="{P}" xmlns:a="{A}" xmlns:r="{R}"'
def rels(*items):
    return '<Relationships xmlns="'+PK+'">'+''.join(f'<Relationship Id="rId{i}" Type="{R}/{k}" Target="{t}"/>' for i,k,t in items)+'</Relationships>'
def group():
    return ('<p:nvGrpSpPr><p:cNvPr id="1" name="Group"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
            '<p:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/><a:chOff x="0" y="0"/><a:chExt cx="0" cy="0"/></a:xfrm></p:grpSpPr>')
def textbox(i,text,hidden=False):
    # Separate vertically on slides, no unknown overlaps.
    y=320000+(i-2)*1050000
    hid=' hidden="1"' if hidden else ''
    return (f'<p:sp><p:nvSpPr><p:cNvPr id="{i}" name="Synthetic text {i}"{hid}/><p:cNvSpPr txBox="1"/><p:nvPr/></p:nvSpPr>'
            f'<p:spPr><a:xfrm><a:off x="400000" y="{y}"/><a:ext cx="7900000" cy="600000"/></a:xfrm>'
            '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/><a:ln><a:noFill/></a:ln></p:spPr>'
            '<p:txBody><a:bodyPr wrap="square"/><a:lstStyle/><a:p><a:r><a:rPr lang="zh-CN" sz="2200">'
            '<a:solidFill><a:srgbClr val="102030"/></a:solidFill></a:rPr><a:t>'+escape(text)+'</a:t></a:r></a:p></p:txBody></p:sp>')
def tree(body=''):return '<p:cSld><p:spTree>'+group()+body+'</p:spTree></p:cSld>'
def slide(lines,hidden=False):
    state=' show="0"' if hidden else ''
    return f'<p:sld {NS}{state}>'+tree(''.join(textbox(i,t,h) for i,(t,h) in enumerate(lines,2)))+'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sld>'
def theme():
    names='dk1 lt1 dk2 lt2 accent1 accent2 accent3 accent4 accent5 accent6 hlink folHlink'.split()
    colors='102030 FFFFFF 223649 EEF4F5 006E6B B25A29 534C91 30784D A33C57 3166A5 104B97 6E3985'.split()
    col=''.join(f'<a:{k}><a:srgbClr val="{v}"/></a:{k}>' for k,v in zip(names,colors))
    fonts=''.join(f'<a:{k}><a:latin typeface="sans-serif"/><a:ea typeface=""/><a:cs typeface=""/></a:{k}>' for k in ('majorFont','minorFont'))
    fill='<a:solidFill><a:schemeClr val="phClr"/></a:solidFill>'
    styles='<a:fillStyleLst>'+fill*3+'</a:fillStyleLst><a:lnStyleLst>'+('<a:ln w="12700">'+fill+'<a:prstDash val="solid"/></a:ln>')*3+'</a:lnStyleLst><a:effectStyleLst>'+('<a:effectStyle><a:effectLst/></a:effectStyle>')*3+'</a:effectStyleLst><a:bgFillStyleLst>'+fill*3+'</a:bgFillStyleLst>'
    return f'<a:theme xmlns:a="{A}" name="Synthetic"><a:themeElements><a:clrScheme name="Demo">{col}</a:clrScheme><a:fontScheme name="System">{fonts}</a:fontScheme><a:fmtScheme name="Simple">{styles}</a:fmtScheme></a:themeElements></a:theme>'
def parts():
    out={'_rels/.rels':rels((1,'officeDocument','ppt/presentation.xml'))}
    overrides={'ppt/presentation.xml':M+'presentation.main+xml','ppt/slideMasters/slideMaster1.xml':M+'slideMaster+xml','ppt/slideLayouts/slideLayout1.xml':M+'slideLayout+xml','ppt/theme/theme1.xml':'application/vnd.openxmlformats-officedocument.theme+xml'}
    pids=''.join(f'<p:sldId id="{255+i}" r:id="rId{i}"/>' for i in (2,1,3))
    out['ppt/presentation.xml']=f'<p:presentation {NS}><p:sldMasterIdLst><p:sldMasterId id="2147483648" r:id="rId4"/></p:sldMasterIdLst><p:sldIdLst>{pids}</p:sldIdLst><p:sldSz cx="9144000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>'
    out['ppt/_rels/presentation.xml.rels']=rels(*[(i,'slide',f'slides/slide{i}.xml') for i in (1,2,3)],(4,'slideMaster','slideMasters/slideMaster1.xml'))
    cm='bg1="lt1" tx1="dk1" bg2="lt2" tx2="dk2" '+' '.join(f'{k}="{k}"' for k in ['accent1','accent2','accent3','accent4','accent5','accent6','hlink','folHlink'])
    out['ppt/slideMasters/slideMaster1.xml']=f'<p:sldMaster {NS}>'+tree()+f'<p:clrMap {cm}/><p:sldLayoutIdLst><p:sldLayoutId id="2147483649" r:id="rId1"/></p:sldLayoutIdLst></p:sldMaster>'
    out['ppt/slideMasters/_rels/slideMaster1.xml.rels']=rels((1,'slideLayout','../slideLayouts/slideLayout1.xml'),(2,'theme','../theme/theme1.xml'))
    out['ppt/slideLayouts/slideLayout1.xml']=f'<p:sldLayout {NS} type="blank" preserve="1">'+tree()+'<p:clrMapOvr><a:masterClrMapping/></p:clrMapOvr></p:sldLayout>'
    out['ppt/slideLayouts/_rels/slideLayout1.xml.rels']=rels((1,'slideMaster','../slideMasters/slideMaster1.xml'))
    out['ppt/theme/theme1.xml']=theme()
    pages={1:[('本周交班记录',False),('蓝色便签只作演示。',False),('虚构隐藏文本框：不要添加。',True)],
           2:[('本周待办',False),('周五上午核对封面。',False),('周一整理交班记录。',False)],
           3:[('虚构隐藏备用页：不要添加。',False)]}
    for i,lines in pages.items():
        n=f'ppt/slides/slide{i}.xml';out[n]=slide(lines,i==3);overrides[n]=M+'slide+xml'
        out[f'ppt/slides/_rels/slide{i}.xml.rels']=rels((1,'slideLayout','../slideLayouts/slideLayout1.xml'))
    out['[Content_Types].xml']=f'<Types xmlns="{CT}"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'+''.join(f'<Override PartName="/{n}" ContentType="{v}"/>' for n,v in sorted(overrides.items()))+'</Types>'
    return out
def write(dest):
    with dest.open('xb') as raw,ZipFile(raw,'w') as z:
        for name,content in sorted(parts().items()):
            info=ZipInfo(name,(1980,1,1,0,0,0));info.create_system=3;info.external_attr=0o100644<<16;info.compress_type=ZIP_STORED
            z.writestr(info,('<?xml version="1.0" encoding="UTF-8"?>'+content).encode())
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('new_pptx_path',type=Path);write(a.parse_args().new_pptx_path)
