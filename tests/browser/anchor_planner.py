"""Keyboard and release checks with all network requests intercepted."""
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

STATIC = Path(__file__).resolve().parents[2]/'onboardmimic/console/static'


def check(browser, mobile, backend='anchor1'):
    page = browser.new_page(locale='en' if mobile else 'zh-CN')
    if mobile:
        page.set_viewport_size({'width':390,'height':844})
    state = dict(backend='anchor1', backend_label='Anchor 1', robot='G1', state='active',
                 capabilities=['planner','pose'], input_mode='planner', planner_control_allowed=True,
                 mode='onboard_real', motion_enabled=True, default_speed=.5, max_speed=.5,
                 telemetry=dict(fresh=True,valid=True,faults=[]),
                 input_modes=[dict(id='planner',role='input'),dict(id='pose'),dict(id='skydive')])

    if backend=='sonic':
        state.update(backend='sonic', backend_label='SONIC', state='stopped', setup_ready=False,
                     input_modes=state['input_modes'][:2], max_speed=5,
                     stationary=True, pose_input_ready=True, input_mode_switch_available=True)
    else:
        state.update(state='stopped', skydive=dict(ready=False, actions=[], profile='medium'))
        if backend=='standing':
            state['input_modes'][0]['role']='standing'
            state.update(capabilities=['pose'],planner_control_allowed=False)
    writes = []

    def respond(route):
        if route.request.method != 'GET':
            writes.append(route.request.url)
        path = urlsplit(route.request.url).path
        if path=='/api/controller':
            return route.fulfill(json=state)
        if path=='/api/session':
            return route.fulfill(json={'token':'fixture'})
        file = STATIC/({'/real':'index.html','/real/remote':'mobile.html'}.get(path,path.lstrip('/')))
        if file.is_file() and file.resolve().parent==STATIC:
            return route.fulfill(path=file)
        return route.fulfill(json={})

    page.route('**/*',respond)
    page.goto('http://fixture.test/real'+('/remote' if mobile else ''))
    if backend!='sonic':
        expect(page.locator('#pose-panel')).to_be_visible()
        expect(page.locator('#shortcut-help')).to_contain_text('Right A' if mobile else '右手柄 A')
        expect(page.locator('#shortcut-help')).to_contain_text('Pose')
        expect(page.locator('#mode-shortcut')).to_have_count(0)
        expect(page.locator('#pose-panel .pose-device-switch')).to_be_hidden()
        page.locator('#planner-tab').click()
        for phase in ('loading','preparing','prepared','starting_policy'):
            state.update(state=phase)
            expect(page.locator('body')).to_have_attribute('data-controller-state',phase)
            expect(page.locator('#planner-panel')).to_be_visible()
            expect(page.locator('#waiting')).to_be_hidden()
            expect(page.locator('#select-pose')).to_be_disabled()
            expect(page.locator('#anchor-speed')).to_be_disabled()
        page.locator('#skydive-tab').click()
        expect(page.locator('#skydive-panel')).to_be_visible()
        expect(page.locator('#sky-toggle')).to_be_disabled()
        state.update(state='active')
        expect(page.locator('body')).to_have_attribute('data-controller-state','active')
        expect(page.locator('#skydive-panel')).to_be_visible()
        page.locator('#planner-tab').click()
        assert not writes,writes
        if backend=='standing':
            expect(page.locator('#planner-tab')).to_have_text('Standing' if mobile else '站立')
            expect(page.locator('#anchor-speed')).to_be_hidden()
            page.close()
            return
    expect(page.locator('#planner-tab')).to_have_text('Planner')
    speed = page.locator('#speed' if backend=='sonic' else '#anchor-speed')
    expect(speed).to_be_visible()
    if backend=='sonic':
        expect(page.locator('#skydive-tab')).to_be_hidden()
        expect(speed).to_be_disabled()
        page.keyboard.press('w')
        page.locator('#pose-tab').click()
        expect(page.locator('#pose-panel')).to_be_visible()
        expect(page.locator('#select-pose')).to_be_visible()
        expect(page.locator('#select-pose')).to_be_disabled()
        state.update(state='prepared',setup_ready=True,pose_ready=True)
        expect(page.locator('#start')).to_be_enabled()
        expect(page.locator('#pose-panel')).to_be_visible()
        expect(page.locator('#select-pose')).to_be_disabled()
        page.locator('#planner-tab').click()
        expect(speed).to_be_disabled()
        assert not writes,writes
        state.update(state='active',pose_ready=False)
        expect(speed).to_be_enabled()
        page.close()
        return
    expect(speed).to_be_enabled()
    expect(page.locator('#speed')).to_be_hidden()
    expect(speed.locator('option')).to_have_text(['0.3','0.4','0.5'])
    expect(speed).to_have_value('0.3')
    with page.expect_request('**/api/control') as initial:
        page.keyboard.down('w')
    page.keyboard.up('w')
    assert initial.value.post_data_json['speed']==.3
    speed.select_option('0.4')
    state.update(planner_phase='planning')
    expect(page.locator('#message')).to_contain_text('Planning' if mobile else '正在规划')
    for key,field in [('w','move'),('q','turn')]:
        with page.expect_request('**/api/control') as sent:
            page.keyboard.down(key)
        request = sent.value.post_data_json
        assert request[field]==('forward' if key=='w' else 'left') and request['speed']==.4
        with page.expect_request(lambda r: r.url.endswith('/api/control') and r.post_data_json.get('stop')) as stop:
            page.keyboard.up(key)
        assert stop.value.post_data_json['seq']>request['seq']
        state.update(planner_phase='ready')
        expect(page.locator('#message')).to_have_text('')
    page.close()


if __name__=='__main__':
    with sync_playwright() as playwright:
        for engine in (playwright.chromium,playwright.webkit):
            browser = engine.launch(headless=True)
            for mobile in (False,True):
                check(browser,mobile)
                check(browser,mobile,'standing')
                check(browser,mobile,'sonic')
            browser.close()
            print(engine.name,'Anchor Planner and SONIC idle preview passed')
