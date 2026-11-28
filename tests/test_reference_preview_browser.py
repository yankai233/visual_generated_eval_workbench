"""Uploaded images open the original asset, with zoom and multi-image navigation."""
import io
import os

import pytest
from PIL import Image

pytestmark = pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'), reason='requires workbench + Playwright')


@pytest.mark.parametrize('task,count',[('LightGuidedRelighting',1),('Relighting',1),('TI2I',1),('BackgroundRelighting',2),('MultiReference',2)])
def test_reference_thumbnails_and_active_preview_open_originals(task,count):
    from playwright.sync_api import sync_playwright,expect
    files=[]
    for name,color,size in [('source.png','red',(1600,900)),('background.png','blue',(900,1600))]:
        data=io.BytesIO();Image.new('RGB',size,color).save(data,format='PNG')
        files.append({'name':name,'mimeType':'image/png','buffer':data.getvalue()})
    with sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':1500,'height':1000})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.route('**/api/bootstrap',lambda route:route.fulfill(json={'pipelines':[{
            'name':'livelight','display_name':'LiveLight','group':'Relighting','supported_tasks':[task],
            'supported_devices':['cpu'],'max_reference_images':None,'requires_prompt':False,
            'configs':['default'],'config_statuses':{'default':{'available':True,'issues':[]}}}],
            'gpus':[],'jobs':[],'benchmarks':[]}))
        page.goto(os.environ['WORKBENCH_BROWSER_URL'],wait_until='networkidle')
        w=page.locator('pipeline-workspace').first;w.locator('#taskType').select_option(task)
        w.locator('#imageInput').set_input_files(files[:count])
        expect(w.locator('.reference-slot.filled')).to_have_count(count)
        original_urls=w.locator('.reference-slot img').evaluate_all('els=>els.map(el=>el.src)')
        before_dimensions=[w.locator('#widthInput').input_value(),w.locator('#heightInput').input_value()]
        w.locator('[data-reference-index="0"]').click()
        dialog=w.locator('#benchmarkImageDialog');image=dialog.locator('#benchmarkPreviewImage')
        expect(dialog).to_be_visible();expect(image).to_be_visible()
        assert image.evaluate('el=>[el.naturalWidth,el.naturalHeight]')==[1600,900]
        assert image.get_attribute('src')==original_urls[0]
        assert image.bounding_box()['width']>500
        dialog.locator('#benchmarkImageZoom').select_option('actual')
        expect(image).to_have_css('width','1600px')
        dialog.locator('#benchmarkImageZoom').select_option('2')
        assert image.bounding_box()['width']>1000
        if count==2:
            dialog.locator('#benchmarkNextImage').click();expect(image).to_have_attribute('src',original_urls[1])
            expect(dialog.locator('#benchmarkImageDetails')).to_contain_text('900 × 1600')
            page.keyboard.press('ArrowLeft');expect(image).to_have_attribute('src',original_urls[0])
        page.keyboard.press('Escape');expect(dialog).not_to_be_visible()
        w.locator('[data-preview-reference]').click();expect(dialog).to_be_visible()
        expect(image).to_have_attribute('src',original_urls[0])
        dialog.locator('#closeBenchmarkImageBtn').click()
        if count==1:
            assert [w.locator('#widthInput').input_value(),w.locator('#heightInput').input_value()]==before_dimensions
            w.locator('[data-remove-reference="0"]').first.click()
            expect(w.locator('.reference-slot.filled')).to_have_count(0)
            expect(dialog).not_to_be_visible()
            w.locator('#imageInput').set_input_files(files[1])
            w.locator('[data-preview-reference]').click();expect(image).to_be_visible()
            assert image.get_attribute('src')!=original_urls[0]
            assert image.evaluate('el=>[el.naturalWidth,el.naturalHeight]')==[900,1600]
        assert not errors
        browser.close()
