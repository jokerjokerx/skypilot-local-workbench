"""Real local browser media metadata, no play/seek/pixel extraction. Inputs are created by FFmpeg
or local fixture construction in a private temp folder. SKYPILOT_CHROMIUM and loopback URL required.
No assertion about the integrity of a whole stream: only browser container metadata is requested."""
import os,sys,re,struct,subprocess
from pathlib import Path
from hashlib import sha256
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect

base=sys.argv[1].rstrip('/');u=urlsplit(base);assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and not u.path and not u.query
with TemporaryDirectory(prefix='sky-metadata-only-') as t,sync_playwright() as pw:
    work=Path(t);scope=work/'scope';scope.mkdir()
    for name,w,h,dur,c in [('a-h264.mp4',160,90,'1.2','libx264'),('b-vp8.webm',208,112,'2.4','libvpx'),('c-vp9.mp4',192,96,'1.6','libvpx-vp9')]:
        subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i',f'color=size={w}x{h}:rate=10:duration={dur}:color=blue','-map','0:v','-an','-map_metadata','-1','-c:v',c,'-threads','1','-pix_fmt','yuv420p',str(scope/name)],check=True)
    # Actual audio-ONLY *silent* container. No media is ever played.
    subprocess.run(['ffmpeg','-v','error','-nostdin','-f','lavfi','-i','anullsrc=sample_rate=16000:channel_layout=mono','-t','0.4','-vn','-map_metadata','-1','-c:a','libopus',str(scope/'d-silent.webm')],check=True)
    good=(scope/'c-vp9.mp4').read_bytes()
    (scope/'e-renamed.webm').write_bytes(good); (scope/'f-fake.mp4').write_bytes(b'not a recognized media container')
    (scope/'g-broken.mp4').write_bytes(good[:int.from_bytes(good[:4],'big')]+b'incomplete moov')
    (scope/'h-other.mov').write_bytes(good);(scope/'i-empty.mp4').write_bytes(b'')
    CAP=32*1024**2
    with (scope/'j-limit.mp4').open('wb') as out:
        out.write(good);out.write(struct.pack('>I4s',CAP-len(good),b'free'));out.truncate(CAP)
    with (scope/'k-over.mp4').open('wb') as out:out.truncate(CAP+1)
    start={p.name:sha256(p.read_bytes()).hexdigest() for p in scope.iterdir()}
    browser=pw.chromium.launch(executable_path=os.environ['SKYPILOT_CHROMIUM'],args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    page=browser.new_page(viewport={'width':360,'height':720},locale='zh-CN');errors=[];blocked=[];nonget=[];downloads=[]
    def request(route):
        r=route.request
        if not r.url.startswith(base+'/'):blocked.append(r.url);route.abort();return
        if r.method!='GET':nonget.append(r.url[len(base):])
        route.continue_()
    page.route('**/*',request);page.on('pageerror',lambda e:errors.append(str(e)));page.on('download',lambda d:downloads.append(d.suggested_filename))
    page.add_init_script("""window.trace={reads:[],made:[],freed:[],played:0,playing:0,seeks:0,hold:false,last:null};
      const read=FileReader.prototype.readAsArrayBuffer;FileReader.prototype.readAsArrayBuffer=function(b){trace.reads.push(b.size);return read.call(this,b)};
      const make=URL.createObjectURL.bind(URL),free=URL.revokeObjectURL.bind(URL);
      URL.createObjectURL=b=>{const u=make(b);trace.made.push([u,b.size,b.type]);return u};URL.revokeObjectURL=u=>{trace.freed.push(u);free(u)};
      const pr=HTMLMediaElement.prototype, d=Object.getOwnPropertyDescriptor(pr,'src'), play=pr.play;
      pr.play=function(){++trace.played;return play.call(this)};
      Object.defineProperty(pr,'src',{...d,set(v){
        if(this.tagName==='VIDEO'){
          if(!this.paused||this.autoplay||!this.muted||this.controls||this.isConnected||this.preload!=='metadata')throw Error('Unexpected media playback');
          this.addEventListener('playing',()=>++trace.playing);this.addEventListener('seeking',()=>++trace.seeks);
          if(trace.hold){trace.last=this.onloadedmetadata;document.documentElement.dataset.mediaPending='yes';return;}
        }
        d.set.call(this,v);
      }});
    """)
    page.goto(base+'/#local-files');panel=page.locator('#local-files');info=panel.locator('[data-local-info]');inspect=panel.locator('[data-video-inspect]');rows=panel.locator('[data-local-results]')
    def select_scope():
        if not panel.evaluate('e=>e.open'):panel.locator('summary').click()
        with page.expect_file_chooser() as ch:panel.locator('[data-local-pick-dir]').click()
        ch.value.set_files(scope);expect(rows).to_contain_text('b-vp8.webm')
    select_scope();page.locator('[data-local-kind]').select_option('video');expect(rows).not_to_contain_text('h-other.mov')
    page.locator('[data-local-kind]').select_option('')
    def snap():return page.evaluate('({reads:trace.reads.length,made:trace.made.length,freed:trace.freed.length})')
    def openfile(name): rows.get_by_role('button').filter(has_text=name).click()
    def probe(name):
        a=snap();openfile(name);expect(inspect).to_be_enabled();assert snap()==a
        inspect.evaluate('(e)=>e.click()');assert snap()==a
        inspect.click()
        return a
    def verify(name,dims,dur):
        a=probe(name);expect(info).to_contain_text(f'时长 {dur} 秒 · 显示尺寸 {dims} 像素')
        expect(info).to_contain_text(f'{(scope/name).stat().st_size:,} 字节');expect(info).to_contain_text('不代表整段可播放')
        assert snap()=={k:v+1 for k,v in a.items()}
    assert snap()=={'reads':0,'made':0,'freed':0}
    verify('b-vp8.webm','208 × 112','2.4');verify('c-vp9.mp4','192 × 96','1.6');verify('j-limit.mp4','192 × 96','1.6')
    probe('a-h264.mp4');expect(info).to_contain_text(re.compile('未验证|160 × 90'));h264=info.text_content()
    for name in ['e-renamed.webm','f-fake.mp4']:
        a=probe(name);expect(info).to_contain_text('文件头与受支持的');assert snap()=={**a,'reads':a['reads']+1}
    for name in ['d-silent.webm','g-broken.mp4']:
        probe(name);expect(info).to_contain_text('时长和显示尺寸未验证');expect(inspect).to_be_enabled()
    for name in ['i-empty.mp4','k-over.mp4','h-other.mov']:
        a=snap();openfile(name);expect(inspect).to_have_count(0);assert a==snap()
    # Withhold the browser callback to exercise real timeout and late-callback races
    # without modifying app state or allowing already-revoked data to reappear.
    page.evaluate('trace.hold=true');probe('b-vp8.webm')
    expect(info).to_contain_text('超时',timeout=9000);expect(inspect).to_be_enabled()
    assert snap()['made']==snap()['freed']
    page.evaluate('trace.hold=false;trace.last()');expect(info).to_contain_text('超时')
    inspect.click();expect(info).to_contain_text('208 × 112')
    for how in ['file','filter','replace','clear','close','stop']:
        select_scope();page.evaluate('trace.hold=true; delete document.documentElement.dataset.mediaPending')
        probe('c-vp9.mp4');expect(page.locator('html')).to_have_attribute('data-media-pending','yes')
        assert snap()['made']==snap()['freed']+1
        if how=='file':openfile('d-silent.webm')
        if how=='filter':panel.locator('[data-local-search]').fill('b-vp8')
        if how=='replace':
            with page.expect_file_chooser() as ch:panel.locator('[data-local-pick-list]').click()
            ch.value.set_files(scope/'j-limit.mp4');expect(rows).not_to_contain_text('c-vp9')
        if how=='clear':panel.locator('[data-local-clear]').click()
        if how=='close':panel.locator('summary').click()
        if how=='stop':page.locator('#stop').click()
        expect(info).not_to_contain_text('正在读取');assert snap()['made']==snap()['freed']
        old=info.text_content();page.evaluate('trace.hold=false;trace.last()');assert info.text_content()==old
    traces=page.evaluate('trace');assert traces['played']==traces['playing']==traces['seeks']==0
    assert max(traces['reads'])<=4096 and [u for u,n,m in traces['made']]==traces['freed']
    assert not page.locator('#local-files video').count() and not blocked and not errors and not downloads and nonget==['/api/stop']
    assert start=={p.name:sha256(p.read_bytes()).hexdigest() for p in scope.iterdir()}
    print('PASS',browser.version,'VP8/WebM 2.4s 208x112, VP9/MP4 1.6s 192x96 including exact 32MiB; H264:',h264,'; fake/renamed/damaged/audio-only/empty/32MiB+1 denied or unverified. Real six-second timeout plus six switch/stop late-races; metadata header max',max(traces['reads']),'bytes; native local Blob URL created/revoked',len(traces['made']),len(traces['freed']),'; 0 plays, playing, seeks, outbound calls, downloads or originals changed.')
    browser.close()
