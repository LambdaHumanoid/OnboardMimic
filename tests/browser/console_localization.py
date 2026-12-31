"""Exercise actual DOM localization with passive controller/preview fixtures."""
import re
from pathlib import Path
from playwright.sync_api import sync_playwright, expect
root=Path(__file__).resolve().parents[2]/'onboardmimic/console/static'
html=re.sub(r'<script[^>]*>.*?</script>','',(root/'index.html').read_text())
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport=dict(width=1100,height=1000))
    errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def fixture(route):
        if route.request.url=='http://fixture.test/real':
            route.fulfill(body=html,content_type='text/html')
        elif route.request.url=='http://fixture.test/skydive.js':
            route.fulfill(path=root/'skydive.js',content_type='application/javascript')
        else:
            route.abort()
    page.route('**/*',fixture)
    page.goto('http://fixture.test/real')
    page.add_style_tag(content=(root/'style.css').read_text())
    page.evaluate('''()=>{
      window.onboardMimicPlatform={update:()=>{}};
      window.fetch=async(url,opts={})=>{
        if(opts.method==='POST')throw Error('No control requests allowed in this fixture');
        let body={};
        if(url==='/api/controller')body={state:'active',backend:'sonic',mode:'onboard_real',robot:'G1',backend_label:'SONIC',capabilities:['planner','pose'],input_mode:'planner',telemetry:{fresh:true,valid:true},pose_adapter_ready:true,pose_input_ready:true,stationary:true,protection_executor:{configured:true,fresh:true,armed:true},joint_health:{fresh:true,joints:[]}};
        if(url==='/api/pico/skeleton')body={available:true,joints:Array.from({length:24},(_,i)=>[0,0,i/24]),delivery:'published',frame_index:123,consistency:{ready:false,reason:'等待姿态一致性检查 / Waiting for pose check'}};
        return {ok:true,json:async()=>body};
      };
    }''')
    page.add_script_tag(content=(root/'i18n.js').read_text())
    page.add_script_tag(url='http://fixture.test/skydive.js')
    page.add_script_tag(content=(root/'app.js').read_text())
    page.add_script_tag(content=(root.parents[1]/'inputs/pico/static/pico-skeleton.js').read_text())
    assert not errors, errors
    for language in ('en','zh-CN','en'):
        page.select_option('#language',language)
        expect(page.locator('#planner-tab')).to_have_text('Planner')
        expect(page.locator('#pose-tab')).to_have_text('Pose')
        heights=[]
        for mode in ('planner','pose'):
            page.locator('#'+mode+'-tab').click()
            page.locator('.joint-health').evaluate('(e)=>e.open=true')
            heights.append(page.locator('#'+mode+'-panel').bounding_box()['height'])
            assert page.locator('.'+mode+'-layout').bounding_box()['height']<=400
            page.wait_for_timeout(650)  # Include later polling/MutationObserver updates.
            if language=='en':
                leftovers=page.evaluate('''()=>{
                  const result=[],walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
                  while(walker.nextNode()){
                    const n=walker.currentNode,e=n.parentElement;
                    if(!e||e.closest('script,style,.language-picker')||!e.getClientRects().length)continue;
                    const range=document.createRange();range.selectNode(n);
                    if(range.getBoundingClientRect().height && /[\\u4e00-\\u9fff]/.test(n.textContent))result.push(n.textContent);
                  }return result;
                }''')
                assert not leftovers,leftovers
            else:
                expect(page.locator('#pose-panel h2')).to_have_text('全身遥操')
        assert heights==[400,400],heights
    page.locator('#message').evaluate('(e)=>e.textContent=""')
    expect(page.locator('#message')).to_be_hidden()
    page.locator('#message').evaluate('(e)=>e.textContent="Test notification"')
    expect(page.locator('#message')).to_be_visible()
    assert not errors,errors
    browser.close()
print('English DOM, dynamic preview/protection/temperature and language round-trip: PASS')
