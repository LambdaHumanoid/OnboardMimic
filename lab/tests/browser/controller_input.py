"""Controller selection UI over local HTTP fixtures; no robot endpoints."""
import threading
from playwright.sync_api import sync_playwright, expect
from onboardmimic_lab.console import make_server


class Client:
    def __init__(self):
        self.controls = dict(configured=True, enabled=False, fresh=dict(left=True, right=False))
        self.actions = []
        self.state = 'idle'
        self.task_id = None

    def status(self):
        return dict(enabled=True, state=self.state, camera=dict(ready=True), counts={}, pending=[],
                    tasks=[dict(id='task-1',name='Cup',description='Move cup')],
                    task_id=self.task_id, controllers=self.controls)

    def runtime_status(self):
        return dict(feedback_continuity=dict(ready=True), lab=dict(record_ready=True))

    def command(self, value):
        self.actions.append(value)
        assert value['action'] == 'controller_draft'
        self.controls.update(task_id=value.get('task_id'), collector_name=value.get('collector_name',''),target={k:v for k,v in value.items() if k!='action'})
        self.task_id = value.get('task_id')
        return self.status()


client = Client()
server = make_server(client)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
try:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        for locale in ('en-US', 'zh-CN'):
            client.controls['enabled'] = False
            client.state = 'idle'
            page = browser.new_page(locale=locale, viewport=dict(width=1100, height=850))
            errors=[]
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://127.0.0.1:'+str(server.server_port))
            expect(page.locator('#controller-enabled')).to_have_count(0)
            expect(page.locator('#controller-target')).to_have_count(0)
            client.controls['enabled']=True
            expect(page.locator('#controller-target-status')).to_be_visible()
            page.locator('#collection-task').select_option('task-1')
            page.locator('#task-collector').fill('Tester')

            expect(page.locator('#controller-target-status')).to_contain_text('Tester')
            assert client.actions[-1] == dict(action='controller_draft', task_id='task-1', collector_name='Tester')
            page.locator('#task-new').click()
            page.locator('#task-name').fill('New task')
            page.wait_for_timeout(700)
            assert client.actions[-1]['task_name']=='New task'
            assert 'task_id' not in client.actions[-1]
            client.state='recording'
            expect(page.locator('#task-name')).to_be_disabled()
            client.state='saved'
            expect(page.locator('#task-name')).to_be_enabled()
            assert not errors, errors
            page.close()
        browser.close()
finally:
    server.shutdown();server.server_close();thread.join()
print('Automatic controller recording context and bilingual UI: PASS')
