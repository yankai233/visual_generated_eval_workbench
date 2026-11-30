import os

import httpx
import pytest

pytestmark=pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'),reason='requires running dataset demo')


def test_single_case_collection_binding_and_rejection():
    from playwright.sync_api import sync_playwright,expect

    base=os.environ['WORKBENCH_BROWSER_URL'].rstrip('/')+'/api/datasets/'
    original=httpx.get(base+'catalog',timeout=60).json()
    case=httpx.get(base+'catalog',params={'collection':'000000009'},timeout=60).json()
    assert len(original['records'])==126
    assert len(case['records'])==9
    assert case['summary']['states']['accepted']==7
    move=next(r for r in case['records'] if r['edit_id']=='move_01_00')
    assert set(move['target_layer_ids'])=={'layer_01','layer_02','layer_03'}
    assert move['transform']['stacking']=='foreground'
    assert all(r['status']=='rejected_visual' and r['attribute_asset']['quality_accepted'] is False
               for r in case['records'] if r['operation']=='attribute')
    assert httpx.get(base+'catalog',params={'collection':'../v2'}).status_code==422
    with sync_playwright() as runtime:
        browser=runtime.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1600,'height':1100});page.set_default_timeout(60000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(os.environ['WORKBENCH_BROWSER_URL']+'/datasets?collection=000000009&uid='+move['uid'])
        expect(page.locator('#recordCount')).to_have_text('7 条')
        expect(page.locator('#collectionSelect')).to_have_value('000000009')
        expect(page.locator('#recordDetail')).to_contain_text('move_01_00')
        page.wait_for_function("() => [...document.querySelectorAll('.image-pair img')].every(i=>i.complete&&i.naturalWidth>0)")
        page.locator('.image-pair').screenshot(path='/tmp/prism-case-000000009-move-ui.png')
        page.locator('#inputMode').select_option('canvas_text')
        expect(page.locator('#externalText')).to_contain_text('man and his dated sign')
        page.locator('#statusFilter').select_option('rejected_visual')
        page.locator('#operationFilter').select_option('attribute')
        expect(page.locator('#recordCount')).to_have_text('2 条')
        expect(page.locator('#recordDetail')).to_contain_text('候选目标图 · 未通过验收')
        expect(page.locator('#recordDetail')).to_contain_text('Attribute-layer quality check failed')
        page.get_by_role('button',name='逐样本耗时',exact=True).click()
        expect(page.locator('#timingRows tr')).to_have_count(9)
        expect(page.locator('#timingRows')).to_contain_text('本次生成')
        page.locator('#collectionSelect').select_option('v2')
        expect(page.locator('#recordCount')).to_have_text('87 条')
        assert not errors,errors
        browser.close()
