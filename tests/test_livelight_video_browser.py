import os
import time
import pytest

pytestmark=pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'),reason='requires updated workbench')


def test_browser_camera_record_upload_light_submit_and_release():
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream'])
        context=browser.new_context(permissions=['camera'],viewport={'width':1500,'height':1050})
        page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)));posts=[]
        page.add_init_script('''window.testTracks=[]; const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
            navigator.mediaDevices.getUserMedia=async o=>{const s=await get(o);window.testTracks.push(...s.getTracks());return s};''')
        def submit(route):
            posts.append(route.request.post_data_json)
            route.fulfill(status=201,json={'id':'camera-test','status':'completed','total':1,'completed':1,'succeeded':1,'failed':0,'progress':1,'results':[],'active':{},'errors':[]})
        page.route('**/api/jobs',submit)
        page.goto(os.environ['WORKBENCH_BROWSER_URL'],wait_until='networkidle')
        w=page.locator('pipeline-workspace').first
        w.locator('[data-mode=custom]').click();w.locator('[data-action=pipeline]').select_option('livelight')
        w.locator('#taskType').select_option('LightGuidedVideoRelighting')
        expect(w.locator('[data-action=pipeline]')).to_have_value('livelight_video')
        expect(w.locator('#imageUploadField')).to_be_hidden()
        expect(w.locator('#liveLightVideoInput')).to_be_visible()
        expect(w.locator('#runBtn')).to_be_disabled()
        w.locator('#openLightCamera').click();expect(w.locator('#recordLightVideo')).to_be_visible()
        expect(w.locator('#lightVideoPreview')).to_be_visible()
        w.locator('#recordLightVideo').click();expect(w.locator('#recordLightVideo')).to_contain_text('停止录制')
        page.wait_for_timeout(1400)
        with page.expect_response('**/api/video-uploads',timeout=120000) as uploaded:
            w.locator('#recordLightVideo').click()
        assert uploaded.value.status==200,uploaded.value.text()
        video=uploaded.value.json()
        expect(w.locator('#lightVideoStatus')).to_contain_text('camera.webm',timeout=120000)
        assert page.evaluate('testTracks.every(t=>t.readyState==="ended")')
        assert video['duration']>.5
        expect(w.locator('#runBtn')).to_be_enabled()
        w.locator('#editLiveLight').click();d=w.locator('#liveLightDialog')
        expect(d.locator('#liveLightImage')).to_have_attribute('src',video['poster_url'])
        d.locator('#liveLight-u').fill('0.3');d.locator('#applyLiveLight').click()
        w.locator('#lightVideoFps').select_option('4')
        w.locator('#runBtn').click();expect(w.locator('#runBtn')).to_be_enabled()
        sample=posts[0]['custom_samples'][0]
        assert posts[0]['pipelines'][0]['pipeline']=='livelight_video'
        assert sample['input_videos']==[video['path']] and sample['input_images']==[]
        assert sample['extra']['relighting']['u']==.3 and sample['extra']['video']['fps']==4
        assert posts[0]['save_images'] is True
        page.reload(wait_until='networkidle');w=page.locator('pipeline-workspace').first
        expect(w.locator('#lightVideoPreview')).to_have_attribute('src',video['url'])
        expect(w.locator('#lightVideoFps')).to_have_value('4')
        w.locator('#openLightCamera').click();expect(w.locator('#recordLightVideo')).to_be_visible()
        w.locator('#taskType').select_option('LightGuidedRelighting')
        expect(w.locator('#liveLightVideoInput')).to_be_hidden()
        assert page.evaluate('testTracks.every(t=>t.readyState==="ended")')
        expect(w.locator('[data-action=pipeline]')).to_have_value('livelight')
        assert not errors
        browser.close()


def test_camera_denial_and_cancel_pending_permission():
    from playwright.sync_api import sync_playwright,expect
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1500,'height':1000})
        def fresh(route):
            data=route.fetch().json();data['jobs']=[];route.fulfill(json=data)
        page.route('**/api/bootstrap',fresh)
        page.goto(os.environ['WORKBENCH_BROWSER_URL'],wait_until='networkidle');w=page.locator('pipeline-workspace').first
        w.locator('[data-mode=custom]').click();w.locator('[data-action=pipeline]').select_option('livelight_video')
        page.evaluate('() => { navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException("denied","NotAllowedError")} }')
        w.locator('#openLightCamera').click();expect(w.locator('#lightVideoError')).to_contain_text('权限未获允许')
        expect(w.locator('#recordLightVideo')).to_be_hidden()
        page.evaluate('''() => { navigator.mediaDevices.getUserMedia=()=>new Promise(resolve=>window.resolveCamera=resolve); }''')
        w.locator('#openLightCamera').click();expect(w.locator('#openLightCamera')).to_have_text('取消打开')
        w.locator('#openLightCamera').click()
        page.evaluate('''window.stopped=false;window.resolveCamera({getTracks:()=>[{stop(){window.stopped=true}}]})''')
        page.wait_for_function('window.stopped===true')
        expect(w.locator('#recordLightVideo')).to_be_hidden()
        browser.close()
