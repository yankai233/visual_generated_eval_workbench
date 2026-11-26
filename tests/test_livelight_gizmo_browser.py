"""Exercise rendered geometry and feedback DURING gestures, not only final form values."""
import re
import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'), reason='requires workbench + Playwright')


@pytest.fixture
def editor():
    from playwright.sync_api import sync_playwright, expect
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=['--no-sandbox'])
        page = browser.new_page(viewport={'width': 1500, 'height': 1050})
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))
        def bootstrap(route):
            data = route.fetch().json()
            data['pipelines'] = [i for i in data['pipelines'] if i['name'] == 'livelight']
            data['jobs'] = []; data['benchmarks'] = []
            route.fulfill(json=data)
        page.route('**/api/bootstrap', bootstrap)
        page.goto(os.environ['WORKBENCH_BROWSER_URL'], wait_until='networkidle')
        w = page.locator('pipeline-workspace').first
        w.locator('#editLiveLight').click()
        d = w.locator('#liveLightDialog')
        expect(d).to_be_visible()
        for key, value in [('u', '.5'), ('v', '.4'), ('z_rel', '.66')]:
            d.locator(f'#liveLight-{key}').fill(value)
        yield page, w, d
        assert not errors
        browser.close()


def values(d):
    return {k: float(d.locator(f'#liveLight-{k}').input_value()) for k in ['u', 'v', 'z_rel']}


def axis_point(d, key):
    return d.locator(f'[data-light-axis="{key}"] .livelight-axis-hit').evaluate('''el => {
        const p = el.getPointAtLength(el.getTotalLength()*.7), q = new DOMPoint(p.x,p.y).matrixTransform(el.getScreenCTM());
        const end = el.getPointAtLength(el.getTotalLength());
        return {x:q.x, y:q.y, dx:end.x/72, dy:end.y/72}; }''')


def geometry(d):
    return d.evaluate('''dialog => {
        const point = (el,x,y) => { const p=new DOMPoint(x,y).matrixTransform(el.getScreenCTM()); return [p.x,p.y]; };
        const bulb=dialog.querySelector('.livelight-bulb');
        return {bulb:point(bulb,24,20), width:bulb.getBoundingClientRect().width,
            axes:[...dialog.querySelectorAll('.livelight-axis-line')].map(el=>{
                const start=el.getPointAtLength(0), end=el.getPointAtLength(el.getTotalLength());
                return {start:point(el,start.x,start.y), end:point(el,end.x,end.y)}; })}; }''')


def assert_connected(d):
    g = geometry(d)
    for axis in g['axes']:
        assert axis['start'] == pytest.approx(g['bulb'], abs=.03)
    return g


def test_depth_scales_entire_connected_gizmo_and_slider_feedback(editor):
    page, w, d = editor
    previous = None
    for z in ['0.01', '0.1', '0.66', '2', '5']:
        d.locator('#liveLight-z_rel').fill(z)
        g = assert_connected(d)
        if previous:
            assert g['width'] < previous['width']
            assert g['bulb'] == pytest.approx(previous['bulb'], abs=.03)
            ratio = g['width'] / previous['width']
            for new, old in zip(g['axes'], previous['axes']):
                new_length = sum((a-b)**2 for a,b in zip(new['end'],new['start']))**.5
                old_length = sum((a-b)**2 for a,b in zip(old['end'],old['start']))**.5
                assert new_length / old_length == pytest.approx(ratio, abs=.002)
        previous = g
        assert d.locator('[data-light-readout=z_rel] span').inner_text() == f'{float(z):.3f}'
    d.locator('#liveLight-z_rel-range').focus(); page.keyboard.press('Home')
    assert values(d)['z_rel'] == .01
    assert_connected(d)


@pytest.mark.parametrize('key', ['u','v','z_rel'])
def test_live_drag_feedback_connection_release_and_repeated_grab(editor, key):
    from playwright.sync_api import expect
    page, w, d = editor
    for repeat in range(3):
        before = values(d); shape = assert_connected(d); point = axis_point(d,key)
        page.mouse.move(point['x'],point['y'])
        expect(d.locator('#liveLightDragStatus')).to_contain_text({'u':'X','v':'Y','z_rel':'Z'}[key])
        page.mouse.down()
        assert values(d) == before  # No teleport on grab.
        expect(d.locator(f'[data-light-axis="{key}"]')).to_have_class('dragging')
        expect(d.locator('#liveLightDragTip')).to_be_visible()
        # Check intermediate frames, starting with a tiny 2px motion.
        for delta in [2,8,20,36]:
            page.mouse.move(point['x']+delta*point['dx'],point['y']+delta*point['dy'])
            now=values(d); g=assert_connected(d)
            assert now[key] != before[key]
            for other in before.keys()-{key}:
                assert now[other] == before[other]
            expect(d.locator('#liveLightDragStatus')).to_contain_text('正在拖动')
            expect(d.locator('#liveLightDragTip')).to_contain_text(f'{now[key]:.3f}')
            assert d.locator(f'[data-light-readout="{key}"] span').inner_text() == f'{now[key]:.3f}'
            if key=='z_rel':
                assert g['width'] < shape['width']
                for new,old in zip(g['axes'],shape['axes']):
                    assert new['end'] != old['end']
        page.mouse.up()
        expect(d.locator('#liveLightDragTip')).to_be_hidden()
        expect(d.locator('.livelight-gizmo')).not_to_have_class(re.compile(r'.*\bis-dragging\b.*'))
        expect(d.locator('#liveLightDragStatus')).to_contain_text('已调整')
        final=values(d)
        page.mouse.move(point['x']-40,point['y']-40)
        assert values(d)==final  # Released pointer cannot keep editing.


def test_outside_capture_cancel_and_escape(editor):
    from playwright.sync_api import expect
    page,w,d=editor
    point=axis_point(d,'u');before=values(d)
    page.mouse.move(point['x'],point['y']);page.mouse.down()
    page.mouse.move(point['x']+900,point['y']+50)
    assert values(d)['u']==1
    expect(d.locator('#liveLightDragStatus')).to_contain_text('已到边界')
    d.locator('#liveLightPlane').dispatch_event('pointercancel',{'pointerId':1})
    page.mouse.up()
    assert values(d)==before
    expect(d.locator('#liveLightDragTip')).to_be_hidden()
    point=axis_point(d,'z_rel')
    page.mouse.move(point['x'],point['y']);page.mouse.down()
    page.mouse.move(point['x']+50*point['dx'],point['y']+50*point['dy'])
    page.keyboard.press('Escape');page.mouse.up()
    expect(d).not_to_be_visible()
    w.locator('#editLiveLight').click()
    expect(d.locator('#liveLightDragTip')).to_be_hidden()
    assert values(d)['z_rel']==.66  # Original config, not cancelled gesture.
    assert_connected(d)


def test_touch_drag_and_corner_handles(editor):
    from playwright.sync_api import expect
    page,w,d=editor
    page.set_viewport_size({'width':600,'height':950})
    page.wait_for_timeout(100)  # ResizeObserver.
    for x,y in [(0,0),(1,0),(0,1),(1,1)]:
        d.locator('#liveLight-u').fill(str(x));d.locator('#liveLight-v').fill(str(y))
        for z in ['.01','2','5']:
            d.locator('#liveLight-z_rel').fill(z)
            assert_connected(d)
            for key in ['u','v','z_rel']:
                path=d.locator(f'[data-light-axis="{key}"] .livelight-axis-hit')
                assert path.evaluate('''el=>{ const p=el.getPointAtLength(el.getTotalLength()*.7),q=new DOMPoint(p.x,p.y).matrixTransform(el.getScreenCTM());
                    return el.getRootNode().elementFromPoint(q.x,q.y)?.closest('[data-light-axis]')===el.parentNode; }'''),(x,y,z,key)
    for key,value in [('u','.5'),('v','.4'),('z_rel','.66')]:d.locator(f'#liveLight-{key}').fill(value)
    point=axis_point(d,'z_rel');before=values(d)
    client=page.context.new_cdp_session(page)
    client.send('Input.dispatchTouchEvent',{'type':'touchStart','touchPoints':[{'x':point['x'],'y':point['y']}]})
    for delta in [5,15,35]:
        client.send('Input.dispatchTouchEvent',{'type':'touchMove','touchPoints':[{'x':point['x']+delta*point['dx'],'y':point['y']+delta*point['dy']}]})
    assert values(d)['z_rel']>before['z_rel']
    assert values(d)['u']==before['u'] and values(d)['v']==before['v']
    expect(d.locator('#liveLightDragTip')).to_be_visible()
    assert_connected(d)
    client.send('Input.dispatchTouchEvent',{'type':'touchEnd','touchPoints':[]})
    expect(d.locator('#liveLightDragTip')).to_be_hidden()


def test_intensity_changes_rendered_light_without_moving_gizmo_and_zero_stays_off(editor):
    from playwright.sync_api import expect
    from PIL import Image, ImageStat
    import io
    page,w,d=editor
    baseline=assert_connected(d)
    samples=[]
    for intensity in [0,.25,1,3]:
        d.locator('#liveLight-intensity').fill(str(intensity))
        g=assert_connected(d)
        assert g==baseline  # Neither bulb size nor XYZ positions change with brightness.
        expect(d.locator('[data-light-readout=intensity] span')).to_contain_text(f'{intensity:.3f}')
        expect(d.locator('#liveLightDragStatus')).to_contain_text('亮度')
        rendered=d.locator('.livelight-light-halo').evaluate('el=>({opacity:Number(getComputedStyle(el).opacity),width:el.getBoundingClientRect().width})')
        # Measure actual rendered glass pixels, not just a changed CSS variable.
        pixels=page.screenshot(clip={'x':g['bulb'][0]-10,'y':g['bulb'][1]-14,'width':20,'height':16})
        rendered['luminance']=sum(a*b for a,b in zip(ImageStat.Stat(Image.open(io.BytesIO(pixels)).convert('RGB')).mean,[.2126,.7152,.0722]))
        samples.append(rendered)
    assert samples[0]['opacity']==0
    for a,b in zip(samples,samples[1:]):
        assert a['luminance']<b['luminance'],samples
        assert a['opacity']<b['opacity'] and a['width']<b['width']
    d.locator('#liveLight-intensity-range').focus();page.keyboard.press('Home')
    expect(d.locator('#liveLight-intensity')).to_have_value('0')
    expect(d.locator('[data-light-readout=intensity] span')).to_contain_text('熄灭')
    point=axis_point(d,'z_rel');page.mouse.move(point['x'],point['y']);page.mouse.down()
    page.mouse.move(point['x']+point['dx']*30,point['y']+point['dy']*30)
    assert d.locator('.livelight-light-halo').evaluate('el=>Number(getComputedStyle(el).opacity)')==0
    assert 'rgba(255, 255, 255, 0)' in d.locator('.livelight-bulb').evaluate('el=>getComputedStyle(el).filter')
    page.mouse.up()
    d.locator('#liveLight-intensity-range').focus();page.keyboard.press('End')
    expect(d.locator('#liveLight-intensity')).to_have_value('3')
    d.locator('#liveLight-intensity').fill('1.51')
    d.locator('#applyLiveLight').click();w.locator('#editLiveLight').click()
    expect(d.locator('#liveLight-intensity')).to_have_value('1.51')
    expect(d.locator('[data-light-readout=intensity] span')).to_have_text('1.510')
    d.locator('#liveLight-intensity').fill('0')
    d.locator('#discardLiveLight').click();w.locator('#editLiveLight').click()
    expect(d.locator('#liveLight-intensity')).to_have_value('1.51')
