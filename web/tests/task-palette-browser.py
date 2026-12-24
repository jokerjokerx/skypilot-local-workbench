"""Chromium test of the actual local SkyPilot application, with no external requests."""
import json
import sys
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright, expect

base = sys.argv[1].rstrip("/")
u = urlparse(base)
assert u.scheme=="http" and u.hostname=="127.0.0.1" and 1024<=u.port<=65535 and not (u.path or u.query or u.fragment)
with sync_playwright() as playwright:
    browser = playwright.chromium.launch(executable_path=sys.argv[2], args=['--no-sandbox'])
    page = browser.new_page(viewport={'width': 360, 'height': 900}, locale='zh-CN')
    calls, invalid, errors = [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    def route(r):
        request = r.request
        if not request.url.startswith(base+"/"):
            invalid.append(request.url)
            r.abort()
            return
        relative=request.url.removeprefix(base)
        if request.method=="POST":
            calls.append(relative)
        r.continue_()
    page.route('**/*',route)
    page.add_init_script("window.paletteStops=0;document.addEventListener('skypilot:stop',()=>paletteStops++);")
    page.goto(base+'/')
    dlg = page.get_by_role('dialog', name='打开一个本机工具')
    modal = page.locator('#task-palette')
    opener = page.get_by_role('button', name='任务面板')
    query = page.get_by_role('combobox', name='工具或任务名称')
    status = page.locator('#task-palette-status')
    input_text = lambda text: query.evaluate("(e,s)=>{e.value=s;e.dispatchEvent(new Event('input',{bubbles:true}));}",text)
    open_key = lambda key='Control+k': page.keyboard.press(key)
    expect(opener).to_be_visible()
    expect(modal).to_be_hidden()
    open_key()
    expect(dlg).to_be_visible()
    expect(query).to_be_focused()
    assert page.evaluate('document.querySelector("#task-palette").scrollWidth <= innerWidth')
    expect(dlg.get_by_role('option')).to_have_count(12)
    page.keyboard.press('Tab')
    assert modal.evaluate("e=>e.contains(document.activeElement)")
    query.focus()
    page.keyboard.press('Enter')  # no query or deliberate selection
    expect(dlg).to_be_visible()
    input_text('查找')
    page.keyboard.press('Enter')  # single prefix result is not an exact selection
    expect(dlg).to_be_visible()
    page.keyboard.press('ArrowDown')
    expect(query).to_have_attribute('aria-activedescendant','task-palette-option-0')
    page.keyboard.press('Enter')
    expect(modal).to_be_hidden()
    expect(page.locator('#local-files')).to_have_attribute('open','')
    expect(page.locator('#local-files summary')).to_be_focused()
    assert not calls and not invalid

    commands = {'清理文本':'local-text','打开应用':'desktop-apps','查看窗口':'window-preview',
                '核对库存':'stock-workbench','比对两表':'stock-compare','查找照片':'local-files'}
    for command,target in commands.items():
        open_key('Meta+k' if target == 'stock-compare' else 'Control+k')
        input_text(command)
        page.keyboard.press('Enter')
        expect(modal).to_be_hidden()
        anchor = page.locator('#'+target)
        expect(anchor).to_have_attribute('open','')
        expect(anchor.locator('summary').first).to_be_focused()
    assert not calls and not invalid

    text = page.get_by_label('原文 A')
    text.evaluate("(e)=>e.value='SYNTHETIC TEXT SHOULD SURVIVE MODAL ESC'")
    text.focus()
    open_key()
    for ignored in ('不打开应用','清理文本然后查看窗口','随便写一件事'):
        input_text(ignored)
        expect(status).to_contain_text('没有匹配')
        page.keyboard.press('Enter')
        expect(dlg).to_be_visible()
    page.keyboard.press('Escape')
    expect(modal).to_be_hidden()
    expect(text).to_be_focused()
    expect(text).to_have_value('SYNTHETIC TEXT SHOULD SURVIVE MODAL ESC')
    assert page.evaluate('paletteStops') == 0
    assert not calls and not invalid
    page.keyboard.press('Escape')
    expect(text).to_have_value('')
    expect(page.locator('#status')).to_contain_text('已停止')
    assert page.evaluate('() => window.paletteStops') == 1
    assert calls == ['/api/stop']

    opener.click()
    expect(query).to_have_value('')
    input_text('清理文本')
    query.evaluate("(e)=>e.dispatchEvent(new CompositionEvent('compositionstart'))")
    page.keyboard.press('Enter')
    expect(dlg).to_be_visible()
    query.evaluate("(e)=>e.dispatchEvent(new CompositionEvent('compositionend'))")
    page.evaluate("document.dispatchEvent(new Event('skypilot:stop'))")
    expect(modal).to_be_hidden()
    expect(opener).to_be_focused()
    opener.click()
    expect(query).to_have_value('')
    assert page.evaluate("localStorage.length===0 && sessionStorage.length===0")
    assert not invalid and not errors, (invalid, errors)
    before_reveal = len(calls)
    input_text('清理文本')
    dlg.get_by_role('option',name='处理文本',exact=False).click()
    expect(page.locator('#local-text summary')).to_be_focused()
    assert len(calls) == before_reveal == 1
    print(json.dumps({'browser':browser.version,'paletteNavRoutes':len(commands),'tests':[
        '320+ mobile width','Ctrl+K and Cmd+K','native focus scope','prefix needs explicit choice','six exact routes',
        'unknown and combined no navigation','mouse choice','IME Enter stays in input','Escape does not clear when dialog open',
        'Escape retains actual app.js global stop when closed','external stop clears palette','no palette-origin requests or storage']}))
    browser.close()
