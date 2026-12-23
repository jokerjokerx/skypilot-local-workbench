"""Exact release stress test: a single normal synthetic directory tree, 5000 plus 1 isolated sibling."""
import argparse,hashlib,json,os,re,tempfile,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
ap=argparse.ArgumentParser();ap.add_argument('url');ap.add_argument('chrome',type=Path);a=ap.parse_args()
assert re.fullmatch(r'http://127\.0\.0\.1:[0-9]{4,5}/?',a.url);url=a.url.rstrip('/')+'/'
clock=time.monotonic
with tempfile.TemporaryDirectory(prefix='sky-qa-cap-') as home:
    root=Path(home);over=root/'overflow';valid=over/'合成批次';valid.mkdir(parents=True);(over/'one-extra.bin').touch()
    data=[b'x'*i for i in range(8)]
    for i in range(5000):(valid/f'file-{i:04d}.txt').write_bytes(data[i%8])
    expected=[{'path':'合成批次/file-%04d.txt'%i,'bytes':i%8} for i in sorted(range(5000),key=lambda k: (-(k%8),k))]
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=str(a.chrome),env={'PATH':'/usr/bin:/bin','HOME':home,'LANG':'C.UTF-8','FONTCONFIG_FILE':os.environ['FONTCONFIG_FILE']},args=['--disable-background-networking','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
        c=b.new_context(accept_downloads=True);bad=[];post=[];dl=[];errors=[]
        def guard(r):
            if not r.request.url.startswith(url):bad.append(r.request.url);return r.abort()
            if r.request.method!='GET':post.append(r.request.url.removeprefix(url))
            r.continue_()
        c.route('**/*',guard);p=c.new_page();p.set_default_timeout(30000);p.on('pageerror',lambda e:errors.append(str(e)));p.on('download',lambda d:dl.append(d.suggested_filename))
        p.add_init_script("""window.n={read:0,bytes:0,fileSize:0};const fd=Object.getOwnPropertyDescriptor(Blob.prototype,'size');
        Object.defineProperty(Blob.prototype,'size',{...fd,get(){if(this instanceof File)n.fileSize++;return fd.get.call(this)}});
        for(const name of ['readAsDataURL','readAsArrayBuffer','readAsText','readAsBinaryString']){const proto=FileReader.prototype,old=proto[name];if(old)proto[name]=function(...x){n.read++;return old.apply(this,x)}}
        for(const name of ['slice','stream','text','arrayBuffer','bytes']){const old=Blob.prototype[name];if(old)Blob.prototype[name]=function(...x){if(this instanceof File)n.read++;return old.apply(this,x)}}
        const old=URL.createObjectURL.bind(URL);URL.createObjectURL=b=>{if(b instanceof File)n.read++;return old(b)};""")
        p.goto(url+'#local-files');q=lambda k:p.locator('[data-local-'+k+']');m=lambda k:q('manifest-'+k)
        def set_folder(folder):
            with p.expect_file_chooser() as dialog:q('pick-dir').press('Enter')
            start=clock();dialog.value.set_files(folder);return start
        beg=set_folder(over);expect(q('status')).to_contain_text('5,000',timeout=60000);expect(q('manifest')).to_be_hidden();assert p.evaluate('n')=={'read':0,'bytes':0,'fileSize':0} and not dl
        limitms=round((clock()-beg)*1000)
        beg=set_folder(valid);expect(q('results').get_by_role('button')).to_have_count(50,timeout=60000);expect(q('status')).to_contain_text('5000 / 5000',timeout=1000)
        indexms=round((clock()-beg)*1000)
        q('search').fill('file-');q('order').select_option('size');start=clock();m('open').press('Enter');expect(m('rows').locator('li')).to_have_count(20)
        assert m('rows').locator('bdi').all_text_contents()==[r['path'] for r in expected[:20]];expect(m('range')).to_contain_text('5000')
        reviewms=round((clock()-start)*1000);assert not dl
        st=clock()
        with p.expect_download() as ev:m('confirm').press('Enter')
        d=ev.value;assert not d.failure() and d.suggested_filename=='skypilot-file-list.json';block=d.path().read_bytes(); handoffms=round((clock()-st)*1000)
        assert json.loads(block.decode())=={'version':1,'files':expected}
        assert str(over).encode() not in block and b'one-extra' not in block and len(block)<1_000_000
        assert p.evaluate('n.read')==0 and not post and not bad and not errors and dl==['skypilot-file-list.json']
        print(json.dumps({'chromium':b.version,'count5001':'refused unlisted; 0 File.size or content probes measured','count5000':'all entries reopened and checked path/order/bytes','filter':'file-, size descending; equal sizes ranked by file number','jsonBytes':len(block),'sourceReadCalls':0,'networkNonGet':0,'nonlocal':0,'downloads':1,'msThisCloudOnly':{'setFileChooserThroughLimitVisible':limitms,'setFileChooserThrough5000CountAndFirst50Visible':indexms,'pressPreviewThroughFirst20Compared':reviewms,'pressConfirmThroughReadDownloadedBytes':handoffms},'fixturePayloadTotalBytes':sum(r['bytes'] for r in expected)},ensure_ascii=False));b.close()
