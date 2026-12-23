"""Inspection of integrated desktop, local guide, file preview and text on a narrow viewport."""
import json, os, sys, re, statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright
base=sys.argv[1].rstrip('/')+'/';u=urlsplit(base);assert (u.scheme,u.hostname)==('http','127.0.0.1') and u.port
out=Path(sys.argv[3]) if len(sys.argv)>3 else None
if out:out.mkdir(parents=True,exist_ok=True)
with TemporaryDirectory(prefix="sky-ux-mobile-") as d, sync_playwright() as pw:
    tmp=Path(d)
    names={f'数据{i:02d}.txt':f'文档{i}\n' for i in range(1,39)}
    names['01-目录.md']='# 今日记录\n'+'说明\n'*48+'## 结束\n'
    names['02-样表.csv']=','.join('列'+str(i) for i in range(12))+'\n'+','.join('长文本单位'+str(i) for i in range(12))
    for k,v in names.items():(tmp/k).write_text(v)
    browser=pw.chromium.launch(executable_path=sys.argv[2],args=['--disable-background-networking','--disable-dev-shm-usage','--no-proxy-server','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
    ctx=browser.new_context(viewport={'width':320,'height':640},locale='zh-CN',reduced_motion='reduce')
    applied=[]; denied=[];errors=[];obs={}
    def guard(r):
        if not r.request.url.startswith(base):denied.append(r.request.url);r.abort();return
        if r.request.method!='GET':applied.append(r.request.url)
        r.continue_()
    ctx.route('**/*',guard)
    # Read-only observation of the explicit preview's local file reads.
    ctx.add_init_script("""window.previewReads=0;for(const k of ['readAsArrayBuffer','readAsDataURL']){
      const original=FileReader.prototype[k]; FileReader.prototype[k]=function(...args){
        window.previewReads+=1;return original.apply(this,args);};}""")
    p=ctx.new_page();p.on('pageerror',lambda e:errors.append(str(e)));p.goto(base+'#local-files')
    def no_overflow(page):
        return page.evaluate('({actual:document.documentElement.scrollWidth,viewport:innerWidth})')
    with p.expect_file_chooser() as choose:p.locator('[data-local-pick-list]').press('Enter')
    choose.value.set_files([tmp/k for k in names])
    rows=p.locator('[data-local-results] button')
    expect(rows).to_have_count(len(names))
    toggle=p.locator('[data-local-overview-toggle]');toggle.press('Enter')
    expect(toggle).to_have_attribute('aria-expanded','true')
    if out: toggle.scroll_into_view_if_needed();p.screenshot(path=str(out/'file-overview-320.png'))
    p.locator('[data-local-select-report]').press('Enter')
    sel=p.locator('[data-local-overview-report]')
    expect(sel).to_be_focused()
    assert sel.evaluate('e=>e.selectionStart===0 && e.selectionEnd===e.value.length')
    obs['overviewWidth']=no_overflow(p)
    assert sel.evaluate('e=>e.clientWidth >= .9*document.getElementById("local-files").clientWidth'), 'capacity textarea cramped'
    toggle.press('Enter')
    f=lambda name:rows.filter(has_text=name)
    f('01-目录.md').press('Enter');expect(p.locator('[data-local-title]')).to_have_text('01-目录.md')
    chooser=p.get_by_role('combobox',name='选择要定位的标题行'); expect(chooser).to_be_visible()
    # With forty results from a folder, one Tab must reach the selected file's preview
    # shortcut; entering it must neither re-read the file nor replace the document.
    fragment=p.evaluate('location.hash')
    before=p.evaluate('window.previewReads')
    first=f('01-目录.md')
    expect(first).to_be_focused()
    p.keyboard.press('Tab')
    jump=p.get_by_role('link',name='前往所选文件的预览')
    expect(jump).to_have_count(1);expect(jump).to_be_focused()
    p.keyboard.press('Enter')
    expect(p.locator('[data-local-title]')).to_be_focused()
    p.keyboard.press('Tab')
    ret=p.get_by_role('link',name='返回刚才的文件')
    expect(ret).to_be_focused();p.keyboard.press('Enter')
    expect(first).to_be_focused()
    assert p.evaluate('location.hash')==fragment
    assert before==p.evaluate('window.previewReads')==1
    obs['tabsFirstResultToPreviewShortcut']=1
    chooser.select_option(index=1);p.get_by_role('button',name='跳到标题').press('Enter')
    expect(p.locator('[data-outline-current]')).to_have_text('## 结束')
    obs['outlineWidth']=no_overflow(p)
    f('02-样表.csv').press('Enter')
    grid=p.get_by_role('region',name='CSV 只读数据，可滚动')
    expect(grid).to_be_visible()
    grid.focus();p.keyboard.press('End');p.keyboard.press('ArrowRight')
    obs['grid']=grid.evaluate('e=>({visible:e.clientWidth,content:e.scrollWidth})')
    obs['csvWidth']=no_overflow(p)
    if out: grid.scroll_into_view_if_needed();p.screenshot(path=str(out/'file-grid-320.png'))
    p.locator('[data-local-send]').press('Enter');a=p.locator('#local-text-a');expect(a).to_be_focused()
    mode=p.locator('#local-text-mode');mode.select_option('ordered');b=p.locator('#local-text-b');b.fill('合成对照\n末行')
    mode.select_option('count');mode.select_option('ordered');expect(b).to_have_value('合成对照\n末行')
    p.locator('#local-text-run').press('Enter')
    expect(p.locator('#local-text-output')).to_be_visible()
    obs['textWidth']=no_overflow(p)
    if out: p.locator('#local-text-result').scroll_into_view_if_needed();p.screenshot(path=str(out/'text-320.png'))
    with p.expect_popup() as e:p.get_by_role('link',name=re.compile('入门指南')).press('Enter')
    help=e.value;help.wait_for_load_state()
    obs['guideWidth']=no_overflow(help)
    assert help.evaluate('window.opener==null')
    if out: help.screenshot(path=str(out/'guide-320.png'))
    help.get_by_role('link',name='查看本机运行状态').press('Enter')
    expect(help.locator('#running-version')).to_have_text(re.compile(r'^\d+\.\d+\.\d+$'))
    obs['statusWidth']=no_overflow(help)
    help.get_by_role('link',name='返回入门指南').press('Enter')
    help.close()
    expect(a).to_have_value(names['02-样表.csv']);expect(b).to_have_value('合成对照\n末行')
    assert all(v['actual']==v['viewport'] for k,v in obs.items() if k.endswith('Width'))
    assert names=={path.name:path.read_text() for path in tmp.iterdir()}
    p.locator('[data-local-clear]').press('Enter')
    expect(p.get_by_role('link',name='前往所选文件的预览')).to_have_count(0)
    expect(p.locator('[data-local-back-to-choice]')).to_be_hidden()
    assert not applied and not denied and not errors
    print(json.dumps(obs,ensure_ascii=False))
    browser.close()
