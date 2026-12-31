"""Browser-only SkyDive layout regression. All requests stay in this fixture."""
import base64
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

STATIC = Path(__file__).resolve().parents[2] / "onboardmimic/console/static"
SIZES = [(1470, 867), (1470, 820), (1440, 785), (1280, 685), (1512, 850), (1728, 980), (1920, 1080),
         (1120, 620), (1120, 600), (1024, 700), (1000, 620), (800, 600), (760, 500)]
CHECK_LAYOUT = """() => {
    const failures = [];
    const rect = el => el.getBoundingClientRect();
    const brand = document.querySelector('header h1');
    const tabs = rect(document.querySelector('#workspace nav'));
    const stop = rect(document.querySelector('#estop'));
    if (Math.abs(stop.top + stop.height/2 - tabs.top - tabs.height/2) > 2)
        failures.push('emergency stop outside header row');
    if (!brand.textContent.includes('OnboardMimic') || rect(brand).right >= tabs.left ||
        tabs.right >= rect(document.querySelector('header .header-actions')).left)
        failures.push('SkyDive header order or spacing');
    const actions = document.querySelectorAll('#skydive-panel [data-action]');
    if (actions.length !== 38) failures.push('missing action');
    if (document.querySelectorAll('.sky-cameras figure').length !== 4 ||
        !document.querySelector('#sky-left_wrist_depth') ||
        !document.querySelector('#sky-left_wrist')?.getAttribute('aria-label').length)
        failures.push('missing wrist view');
    if (matchMedia('(min-width:1000px) and (min-height:620px) and (max-aspect-ratio:9/4)').matches) {
        const [rgb, depth, wrist, near] = Array.from(document.querySelectorAll('.sky-cameras figure'), rect);
        const deck = rect(document.querySelector('.sky-deck'));
        if (rgb.right >= depth.left || rgb.bottom >= wrist.top || depth.right >= deck.left ||
            rgb.left !== wrist.left || depth.left !== near.left || rgb.top !== depth.top ||
            wrist.top !== near.top) failures.push('camera and control arrangement');
        if (innerWidth === 1470 && innerHeight >= 820 && rgb.width < 455)
            failures.push(['camera too small',rgb.width]);
        for (const action of ['forward','open','grasp']) {
            const top = side => rect(document.querySelector('[data-action="'+side+'_'+action+'"]')).top;
            if (Math.abs(top('left')-top('right'))>1) failures.push(['unaligned arm controls',action]);
        }
    }
    for (const el of document.querySelectorAll(
            '#skydive-panel button, #workspace nav button, #estop, header summary, header h1, header .version-badge, .sky-cameras figure')) {
        const {left, top, right, bottom, width, height} = rect(el);
        const name = el.id || el.dataset.action || el.tagName;
        if (!width || !height || left < -1 || top < -1 || right > innerWidth + 1 || bottom > innerHeight + 1)
            failures.push([name, left, top, width, height]);
        if (el.tagName === 'FIGURE' && (Math.abs(width * .75 - height) > 1 || height < 70))
            failures.push(['ratio/size', width, height]);
        if (!el.contains(document.elementFromPoint(left + width / 2, top + height / 2)))
            failures.push(['covered', name]);
    }
    if (scrollY || document.documentElement.scrollHeight > innerHeight + 1 ||
        document.documentElement.scrollWidth > innerWidth + 1) failures.push('overflow');
    return failures;
}"""


def check(browser, path, lang):
    page = browser.new_page(locale=lang, viewport={"width": 1470, "height": 867}, device_scale_factor=2)
    writes = []
    jpeg = base64.b64decode(page.evaluate(
        "() => document.createElement('canvas').toDataURL('image/jpeg').split(',')[1]"))
    streams = {}
    requested = []
    live = path == '/' and lang == 'zh-CN'
    guide_data = json.loads((STATIC/'skydive-guide.json').read_text())
    if live:
        guide_data['zh-CN']['goal'] = '<em>自定义目标</em>'
        guide_data['zh-CN']['important'] = '抓取蓝色物品'
    hand_actions = ['left_open', 'left_grasp', 'right_open', 'right_grasp']
    state = dict(backend='anchor1', backend_label='Anchor 1', robot='G1', state='active',
                 mode='onboard_real', motion_enabled=True,
                 stationary=True, input_mode='planner', input_mode_switch_available=True,
                 input_modes=[dict(id='planner', role='standing'), dict(id='pose'), dict(id='skydive')],
                 skydive=dict(ready=True, revision='r1', profile='medium', actions=['walk_forward']+hand_actions,
                              hands={'left': {'ready': True}, 'right': {'ready': True}} if live else {}))

    def route(r):
        name = urlsplit(r.request.url).path
        if r.request.method != 'GET':
            writes.append(name)
            return r.fulfill(json={})
        if name == '/api/controller':
            return r.fulfill(json=state)
        if name == '/api/session':
            return r.fulfill(json={'token': 'fixture'})
        if name == '/api/skydive-config':
            return r.fulfill(json=dict(cameras=['head','depth','left_wrist','left_wrist_depth'] if live else [],
                                       guide=guide_data, example=not live))
        if name.startswith('/api/camera/'):
            requested.append(name)
            assert r.request.headers.get('x-control-token') == 'fixture'
            data = streams.get(Path(name).stem)
            if data is None:
                return r.fulfill(status=503)
            return r.fulfill(body=data, content_type='image/jpeg')
        file = STATIC / {'/': 'index.html', '/real':'index.html', '/sim':'index.html',
                         '/remote': 'mobile.html','/sim/remote':'mobile.html','/real/remote':'mobile.html'}.get(name, name.lstrip('/'))
        if file.is_file() and file.resolve().parent == STATIC:
            return r.fulfill(path=file)
        return r.fulfill(json={})

    page.route('**/*', route)
    page.goto('http://fixture.test' + path)
    page.locator('#language').select_option(lang)
    suffix = '/remote' if path.endswith('/remote') else ''
    expect(page).to_have_url('http://fixture.test/real'+suffix)
    page.locator('#skydive-tab').click()
    expect(page).to_have_url('http://fixture.test/sim'+suffix)
    expect(page.locator('.joint-health')).to_be_hidden()
    expect(page.locator('.sky-cameras figcaption')).to_have_text(
        [('相机视角 ' if lang=='zh-CN' else 'Camera view ')+str(i) for i in range(1,5)])
    expect(page.locator('[data-action="step_fine"]')).to_have_count(0)
    expect(page.locator('[data-action="step_medium"]')).to_have_count(1)
    expect(page.locator('[data-action="step_large"]')).to_have_count(1)
    for profile, zh, en in [('medium','适中幅度','Medium'), ('large','较大幅度','Large'), ('medium','适中幅度','Medium')]:
        state['skydive']['profile'] = profile
        expect(page.locator('#sky-size')).to_contain_text('当前：'+zh if lang=='zh-CN' else 'Current: '+en)
        expect(page.locator('.sky-steps [aria-pressed=true]')).to_have_attribute('data-action','step_'+profile)
        expect(page.locator('.sky-steps [aria-pressed=true]')).to_have_text(zh if lang=='zh-CN' else en)
    pin = page.locator('#sky-pin')
    expect(pin).to_have_attribute('aria-pressed', 'true')
    if not live:
        for side in ('left','right'):
            expect(page.locator('#sky-'+side)).to_have_text('末端 · 未接入' if lang=='zh-CN' else 'End effector · Not connected')
    guide_button = page.locator('#sky-guide-toggle')
    guide = page.locator('#sky-guide')
    expect(guide_button).to_have_text('任务指引' if lang == 'zh-CN' else 'Task guide')
    expect(guide).to_be_hidden()
    guide_button.click()
    expect(guide_button).to_have_attribute('aria-expanded', 'true')
    expect(guide).to_be_visible()
    expect(guide.locator('.sky-guide-title')).to_contain_text('机器人控制' if lang=='zh-CN' else 'Robot control')
    task = guide_data[lang]
    expect(guide.locator('#sky-goal')).to_have_text(task['goal'])
    expect(guide.locator('em,button')).to_have_count(0)
    expect(guide.locator('li')).to_have_text(task['steps'])
    if live:
        expect(guide.locator('.sky-tip-grasp')).to_contain_text(task['important'])
        expect(guide.locator('.sky-tip-grasp')).to_have_css('font-weight', '800')
    else:
        expect(guide.locator('.sky-tip-grasp')).to_have_count(0)
    expect(guide.locator('.sky-tip')).to_have_count(4 if live else 3)
    if not live:
        expect(guide).to_contain_text('示例任务' if lang=='zh-CN' else 'Example task')
        expect(page.locator('.sky-cameras figure span')).to_have_text(
            ['占位 · 未接入相机' if lang=='zh-CN' else 'Mock · No camera']*4)
    expect(page.locator('[data-action="left_grasp"]')).to_be_hidden()
    hit_test = """el => {
        const r = el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
    }"""
    assert page.locator('#estop').evaluate(hit_test)
    assert page.locator('.sky-cameras figure').evaluate_all(
        '(items) => items.length === 4 && items.every(el => el.offsetHeight > 0)')
    page.keyboard.press('Escape')
    expect(guide).to_be_hidden()
    expect(guide_button).to_be_focused()
    if path == '/' and lang == 'zh-CN':
        def paired(n):
            return jpeg[:2] + b'\xff\xfe\x00\x0eOMP1' + n.to_bytes(8, 'big') + jpeg[2:]
        streams.update(head=paired(1), depth=paired(2), left_wrist=paired(10), left_wrist_depth=paired(10))
        expect(page.locator('#sky-left_wrist')).to_be_visible()
        expect(page.locator('#sky-left_wrist_depth')).to_be_visible()
        expect(page.locator('#sky-head')).to_be_hidden()
        streams['depth'] = paired(1)
        expect(page.locator('#sky-head')).to_be_visible()
        expect(page.locator('#sky-depth')).to_be_visible()
        streams['left_wrist_depth'] = paired(11)
        expect(page.locator('#sky-left_wrist')).to_be_hidden()
        expect(page.locator('#sky-left_wrist_depth')).to_be_hidden()
        expect(page.locator('#sky-head')).to_be_visible()
        streams.update(left_wrist=paired(11), head=paired(2))
        expect(page.locator('#sky-head')).to_be_hidden()
        expect(page.locator('#sky-depth')).to_be_hidden()
        expect(page.locator('#sky-left_wrist')).to_be_visible()
        expect(page.locator('#sky-left_wrist_depth')).to_be_visible()
        del streams['left_wrist_depth']
        streams['depth'] = paired(2)
        expect(page.locator('#sky-left_wrist')).to_be_hidden()
        expect(page.locator('#sky-left_wrist_depth')).to_be_hidden()
        expect(page.locator('#sky-head')).to_be_visible()
        for action in hand_actions:
            expect(page.locator(f'[data-action="{action}"]')).to_be_disabled()
        state['input_mode'] = 'skydive'
        for action in hand_actions:
            expect(page.locator(f'[data-action="{action}"]')).to_be_enabled()
        guide_button.click()
        expect(page.locator('#sky-toggle')).to_have_text('返回站立')
        expect(guide).to_be_visible()
        guide_button.click()
        expect(guide).to_be_hidden()
        state['input_mode'] = 'planner'
        streams.clear()
    for width, height in SIZES:
        page.set_viewport_size({'width': width, 'height': height})
        page.evaluate('() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))')
        failures = page.evaluate(CHECK_LAYOUT)
        assert not failures, (path, lang, width, height, failures[:5])
    page.set_viewport_size({'width': 1470, 'height': 867})
    page.mouse.wheel(0, 800)
    page.wait_for_timeout(100)
    assert page.evaluate('scrollY') == 0
    pin.click()
    expect(pin).to_have_attribute('aria-pressed', 'false')
    expect(page.locator('header .platform')).to_be_visible()
    page.evaluate('scrollTo(0, document.body.scrollHeight)')
    assert page.evaluate('scrollY') > 0
    pin.click()
    expect(pin).to_have_attribute('aria-pressed', 'true')
    page.set_viewport_size({'width': 390, 'height': 844})
    expect(pin).to_be_hidden()
    expect(page.locator('header .platform')).to_be_visible()
    guide_button.click()
    expect(guide).to_be_visible()
    assert guide.evaluate('(el)=>el.scrollWidth <= el.clientWidth+1')
    assert guide.evaluate('(el)=>el.getBoundingClientRect().top < document.querySelector(".sky-cameras").getBoundingClientRect().top')
    guide_button.click()
    page.set_viewport_size({'width': 1470, 'height': 867})
    expect(pin).to_have_attribute('aria-pressed', 'true')
    state.update(mode='onboard_isolated',motion_enabled=False)
    expect(guide_button).to_have_count(0)
    page.locator('#pose-tab').click()
    expect(page).to_have_url('http://fixture.test/real'+suffix)
    assert not page.evaluate("document.documentElement.classList.contains('sky-locked')")
    state.update(state='stopped',mode='onboard_real',motion_enabled=True)
    page.goto('http://fixture.test/sim'+suffix+'?test=1#view')
    expect(page.locator('#skydive-panel')).to_be_visible()
    page.locator('#planner-tab').click()
    expect(page).to_have_url('http://fixture.test/real'+suffix+'?test=1#view')
    if not live:
        assert not requested, requested
    assert not writes, writes
    page.close()


if __name__ == '__main__':
    with sync_playwright() as p:
        engine = sys.argv[1] if len(sys.argv) > 1 else 'chromium'
        browser = getattr(p, engine).launch(headless=True)
        for url in ('/', '/remote'):
            for language in ('zh-CN', 'en'):
                check(browser, url, language)
        browser.close()
        print(engine, 'SkyDive layout and local-only page lock passed')
