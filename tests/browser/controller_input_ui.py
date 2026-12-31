"""Local-only browser fixture for Pose input selection; no robot endpoints."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
root=Path(__file__).resolve().parents[2]/'onboardmimic/console/static'
html=(root/'index.html').read_text()
section=html[html.index('<section id="pose-panel"'):html.index('</section>',html.index('<section id="pose-panel"'))+10].replace(' hidden','',1)
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
    for lang in ('en','zh-CN'):
        state=dict(configured=True,enabled=False,fresh=dict(left=True,right=True))
        calls=[]
        page=browser.new_page(viewport=dict(width=1000,height=800))
        def route(r):
            path=r.request.url.split('http://fixture.test')[-1]
            if path=='/api/session':body={'token':'test'}
            elif path=='/api/controller-input':
                if r.request.method=='POST':
                    value=r.request.post_data_json;calls.append(value);state.update(value)
                    assert r.request.headers['x-control-token']=='test'
                body=state
            elif path=='/':
                r.fulfill(content_type='text/html',body='<html lang="'+lang+'"><meta charset="utf-8"><link rel="stylesheet" href="/style.css"><body>'+section+'<script src="/controller-input.js"></script></body></html>');return
            else:
                r.fulfill(content_type='text/javascript' if path.endswith('.js') else 'text/css',body=(root/path[1:]).read_text());return
            r.fulfill(content_type='application/json',body=json.dumps(body))
        page.route('http://fixture.test/**',route)
        page.goto('http://fixture.test/')
        page.evaluate("document.querySelectorAll('.sonic-only').forEach(el=>el.hidden=false)")
        expect(page.locator('#pose-input-device')).to_be_enabled()
        page.locator('#pose-input-device').check()
        expect(page.locator('#pose-input-device')).to_be_checked()
        expect(page.locator('#pose-controller-status')).to_contain_text('✓')
        assert calls==[{'enabled':True}]
        page.reload()
        page.evaluate("document.querySelectorAll('.sonic-only').forEach(el=>el.hidden=false)")
        expect(page.locator('#pose-input-device')).to_be_checked()
        page.locator('#pose-input-device').uncheck()
        expect(page.locator('#pose-controller-status')).to_contain_text('off' if lang=='en' else '关闭')
        assert calls==[{'enabled':True},{'enabled':False}]
        page.evaluate('''() => {
          document.querySelectorAll('.sonic-only').forEach(el=>el.hidden=true);
          document.getElementById('shortcut-help').hidden=false;
        }''')
        expect(page.locator('.pose-device-track')).to_be_hidden()
        expect(page.locator('#mode-shortcut')).to_have_count(0)
        assert calls==[{'enabled':True},{'enabled':False}]
        page.close()
    browser.close()
print('Pose selector first click, reload and bare-hand mode: PASS')
