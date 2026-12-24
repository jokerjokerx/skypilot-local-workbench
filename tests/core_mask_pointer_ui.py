"""Real pointer coordinates at fit/Zoom, DPR 1 and 2.5, scrolled viewport.
Each case decodes the final encoded PNG and compares all RGBA bytes to an
independently rasterized expected image. No actual screenshot/model/AI route.
"""
import io,json,math,os
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
from core_mask_ui import WEB,BASE,ST,unpack
def input_card():
    im=Image.new('RGB',(960,600),'white');d=ImageDraw.Draw(im)
    for x in range(0,960,20):d.line((x,0,959-x,599),fill=(30,100,150),width=2)
    d.rectangle((150,70,550,360),fill=(228,222,173));d.text((170,85),'Synthetic private note',fill='black')
    out=io.BytesIO();im.save(out,'PNG');return {'name':'synthetic-note.png','mimeType':'image/png','buffer':out.getvalue()}
HTML='''<!doctype html><meta charset="utf-8"><meta name="skypilot-session" content="fixture">
<link rel="stylesheet" href="/core-hub.css"><style>
body{padding:0;margin:0} main{width:321.5px;margin-left:11.25px;} .top{height:130px}
#core-vision .cv-viewport{width:310.5px;height:139.5px;overflow:auto;}
</style><div class="top"></div><main><details class="core-input-card" open><summary>fixture</summary>
<section id="core-vision"></section></details></main><script type="module" src="/core-vision.mjs"></script>'''
def footprint(entry,pixelw=960,pixelh=600):
    # Independent expression using one CSS-pixel client cell intersected with
    # the rendered image and projected onto discrete source-space coordinates.
    x,y=entry['p'];left,top,w,h=entry['r']
    x0=max(0,math.floor((max(left,math.floor(x))-left)/w*pixelw))
    y0=max(0,math.floor((max(top,math.floor(y))-top)/h*pixelh))
    x1=min(pixelw,math.ceil((min(left+w,math.floor(x)+1)-left)/w*pixelw))
    y1=min(pixelh,math.ceil((min(top+h,math.floor(y)+1)-top)/h*pixelh))
    return (x0,y0,max(x0+1,x1),max(y0+1,y1))
def expected(a,b):
    x,y=min(a[0],b[0]),min(a[1],b[1])
    return (x,y,max(a[2],b[2])-x,max(a[3],b[3])-y)
def run():
    reports=[];source=input_card()
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv('SKYPILOT_CHROMIUM') or None,args=['--disable-background-networking','--no-proxy-server'])
        for scale in (1,2.5):
            c=b.new_context(device_scale_factor=scale,viewport={'width':700,'height':560},service_workers='block')
            p=c.new_page();p.set_default_timeout(4500);foreign=[];unexpected=[];errors=[];posts=[]
            def intercept(route):
                req=route.request
                if not req.url.startswith(BASE):foreign.append(req.url);route.abort();return
                path=req.url[len(BASE):]
                if path=='':route.fulfill(body=HTML,content_type='text/html;charset=utf-8');return
                if path in ('core-hub.css','core-vision.mjs','vision-mask.mjs','provider-route.mjs') and req.method=='GET':
                    route.fulfill(body=(WEB/path).read_bytes(),content_type='text/css' if path.endswith('.css') else 'text/javascript');return
                if path=='api/ai/status' and req.method=='POST' and req.post_data_json=={}:
                    posts.append(path);route.fulfill(json=ST);return
                unexpected.append(path);route.abort()
            c.route('**/*',intercept);p.on('pageerror',lambda e:errors.append(str(e)))
            p.goto(BASE,wait_until='networkidle')
            el=lambda t:p.locator('#cv-'+t)
            el('file').set_input_files(source);expect(el('image')).to_be_visible();_,orig=unpack(el('image').get_attribute('src'))
            p.evaluate("""()=>{window.clicks=[];const i=document.querySelector('#cv-image');i.addEventListener('click',e=>{
              const r=i.getBoundingClientRect();window.clicks.push({p:[e.clientX,e.clientY],r:[r.x,r.y,r.width,r.height],trusted:e.isTrusted});
            },{capture:true})}""")
            def hit(pos=0):
                rec=p.evaluate("""()=>{const v=document.querySelector('.cv-viewport');v.scrollIntoView({block:'center'});const r=v.getBoundingClientRect();
                  return {l:r.left,t:r.top,w:v.clientWidth,h:v.clientHeight}}""")
                fx,fy=((.18,.26),(.78,.76))[pos];p.mouse.click(rec['l']+rec['w']*fx,rec['t']+rec['h']*fy)
                return p.evaluate('clicks.at(-1)')
            hit();el('mask-start').click();expect(el('mask-corners')).to_be_enabled()
            assert not any(el('mask-'+k).input_value() for k in 'xywh')
            hit();assert not any(el('mask-'+k).input_value() for k in 'xywh')
            el('mask-corners').click();one=hit(0);expect(el('mask-state')).to_contain_text('第一角')
            # No action on first click. Next click is after zoom and content scroll
            # so reusing old getBoundingClientRect would select the wrong region.
            expect(el('mask-add')).to_be_disabled();expect(el('mask-confirm')).to_be_disabled()
            el('zoom').click()
            offsets=p.evaluate("""()=>{const v=document.querySelector('.cv-viewport');v.scrollLeft=360;v.scrollTop=130;return [v.scrollLeft,v.scrollTop]}""")
            assert offsets==[360,130];two=hit(1);r=expected(footprint(one),footprint(two))
            assert one['trusted'] and two['trusted'] and one['r'][2]<320 and two['r'][2]==960
            assert tuple(int(el('mask-'+k).input_value()) for k in 'xywh')==r
            expect(el('mask-areas').locator('li')).to_have_count(0);expect(el('mask-confirm')).to_be_disabled()
            expect(el('mask-add')).to_be_enabled();el('mask-add').click();expect(el('mask-confirm')).to_be_enabled()
            raw,actual=unpack(el('image').get_attribute('src'));want=orig.copy()
            x,y,w,h=r;want.paste((0,0,0,255),(x,y,x+w,y+h));assert actual.tobytes()==want.tobytes()
            # Partially chosen region cannot be accidentally accepted. A trusted keyboard
            # edit cancels point-picking, not the entire accepted set of black rectangles.
            el('mask-corners').click();hit(0);expect(el('mask-confirm')).to_be_disabled()
            el('mask-x').focus();p.keyboard.type('5');expect(el('mask-corners')).to_have_attribute('aria-pressed','false')
            el('mask-clear-fields').click();expect(el('mask-confirm')).to_be_enabled()
            # Layout changed by a theme/extension: reject unknown content geometry and preserve manual controls.
            el('image').evaluate("e=>e.style.paddingLeft='5px'");el('mask-corners').click();hit(1)
            expect(el('mask-state')).to_contain_text('无法可靠映射');assert not any(el('mask-'+k).input_value() for k in 'xywh')
            el('image').evaluate("e=>e.style.paddingLeft=''");el('mask-confirm').click();expect(el('mask-editor')).to_be_hidden()
            assert not foreign and not unexpected and not errors and set(posts)=={'api/ai/status'}
            reports.append({'deviceScaleFactor':p.evaluate('devicePixelRatio'),'fitRenderedWidth':one['r'][2],
                'zoomRenderedWidth':two['r'][2],'pan':offsets,'sourceRect':r,'checkedRgbaPixels':actual.width*actual.height,
                'maskedPngBytes':len(raw),'externalRequests':len(foreign),'otherActions':len(unexpected)})
            c.close()
        b.close();return {'chromium':b.version,'result':'PASS','cases':reports}
if __name__=='__main__':print(json.dumps(run(),indent=2))
