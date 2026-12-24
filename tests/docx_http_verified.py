"""Real local service + independent generated synthetic input. No file API on the host, no external calls."""
import argparse,base64,json
from ai_acceptance import running
from core_document_ui import package,MIME
def run(cmd):
    END='/api/docx/read';seen=[]
    def ok(label,test):assert test,label;seen.append(label)
    with running(cmd,{}) as svc:
        data=package(['周五确认交接','Review by Friday 🌿','未确定'])
        original=bytes(data)
        blob={'base64':base64.b64encode(data).decode()}
        r=svc.api(END,blob)
        ok('only explicit schema from local extractor',set(r)=={'ok','text','paragraphs','tableRows','provider','limitations'} and r['provider']=='local-docx')
        ok('exact independently read field values',r['text']=='周五确认交接\nReview by Friday 🌿\n未确定' and r['paragraphs']==3 and r['tableRows']==0)
        ok('clearly bounded scope labels',isinstance(r['limitations'],list) and len(r['limitations'])>0 and all(isinstance(x,str) and x for x in r['limitations']))
        ok('fresh selection can re-read same package independently',svc.api(END,blob)==r)
        for name,opts in [('missing session',{'omit':('X-SkyPilot-Session',)}),('missing origin',{'omit':('Origin',)}),('wrong origin',{'headers':{'Origin':'https://example.invalid'}})]:
            obj=svc.api(END,blob,403,**opts);ok(name+' denied with no excerpt',not {'text','provider'}.intersection(obj))
        for name,payload in [('empty',{}),('unexpected filename',{**blob,'filename':'synthetic.docx'}),('wrong type',{'base64':False}),('unrecognized file',{'base64':base64.b64encode(b'not a document').decode()})]:
            obj=svc.api(END,payload,400);ok(name+' gives no partial text',not {'text','provider'}.intersection(obj))
        svc.api('/api/stop',{});ok('new human-initiated selection after stop is independent',svc.api(END,blob)==r)
        ok('fixture bytes unchanged',original==data)
    print(json.dumps({'mode':'actual bounded loopback service; generated in-memory document','passed':len(seen),'checks':seen,'liveProvider':False,'OSDesktop':False},ensure_ascii=False))
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('command',nargs='+');run(p.parse_args().command)
