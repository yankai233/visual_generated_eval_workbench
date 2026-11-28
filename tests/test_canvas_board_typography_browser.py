"""Formatting is persisted and the downloaded PNG contains aligned, sized text."""
import base64
import io
import os
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image, ImageChops
from src.data.result_catalog import ResultCatalog
from src.tools.canvas_store import CanvasLayout, CanvasStore
from src.web.canvas_board import canvas_board_router

pytestmark=pytest.mark.skipif(not os.environ.get('WORKBENCH_BROWSER_URL'),reason='requires workbench and Chromium')


def test_style_toolbar_bulk_single_undo_reload_and_export(tmp_path):
    from playwright.sync_api import sync_playwright,expect
    store=CanvasStore(tmp_path/'boards')
    board=store.create(CanvasLayout.model_validate({'title':'文字排版测试','cell_width':240,'rows':[{'label':'IC-Light','cells':[{'caption':'原始人物'},{'caption':'左侧白光'},{'caption':'右侧白光'}]},{'label':'Qwen-Image-2.1','cells':[{'kind':'text','text':'文本内容','caption':'下方白光'}]}]}))
    app=FastAPI();app.include_router(canvas_board_router(store,ResultCatalog(tmp_path/'gen',tmp_path/'bench')))
    with TestClient(app) as client,sync_playwright() as p:
        browser=p.chromium.launch(headless=True,args=['--no-sandbox']);page=browser.new_page(viewport={'width':1500,'height':1000})
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        def api(route):
            u=urlsplit(route.request.url);r=client.request(route.request.method,u.path+('?' +u.query if u.query else ''),content=route.request.post_data or None,headers={'Content-Type':'application/json'})
            route.fulfill(status=r.status_code,body=r.content,content_type='application/json')
        page.route('**/api/canvas/**',api)
        page.goto(os.environ['WORKBENCH_BROWSER_URL']+'/canvas#'+board['id'],wait_until='networkidle')
        page.get_by_role('tab', name='单元格编辑').click()
        page.locator('#boardTextScope').select_option('caption');page.get_by_role('button',name='文字居中',exact=True).click()
        page.locator('#boardTextSize').fill('24');page.locator('#boardTextSize').press('Tab');page.locator('#boardTextFont').select_option('serif')
        for caption in page.locator('.cell-caption').all():
            expect(caption).to_have_css('text-align','center');expect(caption).to_have_css('font-size','24px')
            assert 'Canvas Serif' in caption.evaluate('el=>getComputedStyle(el).fontFamily')
        page.locator('[data-row-label]').first.click()
        expect(page.locator('#boardTextScope')).to_have_value('selected')
        page.get_by_role('button',name='文字居中',exact=True).click()
        page.locator('#boardTextSize').fill('28');page.locator('#boardTextSize').press('Tab')
        row=page.locator('.board-row').first
        label=row.locator('[data-row-label]').bounding_box();cards=row.locator('.board-cell').all()
        left=cards[0].bounding_box();right=cards[-1].bounding_box()
        assert label['x']==pytest.approx(left['x'],abs=1)
        assert label['width']==pytest.approx(right['x']+right['width']-left['x'],abs=1)
        expect(row.locator('[data-row-label]')).to_have_css('text-align','center')
        page.locator('.cell-caption').first.click();page.get_by_role('button',name='文字右对齐',exact=True).click()
        expect(page.locator('.cell-caption').first).to_have_css('text-align','right')
        page.keyboard.press('Control+z');expect(page.locator('.cell-caption').first).to_have_css('text-align','center')
        page.locator('.cell-text').fill('文字格子测试');page.get_by_role('button',name='文字居中',exact=True).click();page.locator('#boardTextFont').select_option('handwriting')
        expect(page.locator('#saveStatus')).to_have_text('已自动保存到服务器')
        saved=store.read(board['id'])
        assert saved['text_styles']['caption']=={'align':'center','font_size':24,'font_family':'serif'}
        assert saved['rows'][0]['row_label_style']['font_size']==28
        page.reload(wait_until='networkidle')
        expect(page.locator('.cell-caption').first).to_have_css('font-size','24px');expect(page.locator('.cell-caption').first).to_have_css('text-align','center')
        assert 'Canvas Handwriting' in page.locator('.cell-text').evaluate('el=>getComputedStyle(el).fontFamily')
        # Export real raster pixels, compare text bounds for left/center/right and larger type.
        exports=page.evaluate('''async () => {
          const {composeBoardImage}=await import('/static/canvas-board-export.js?v=5');
          const results={};
          for(const align of ['left','center','right']) for(const font_size of [16,32]) {
            const board={cell_width:240,rows:[{label:'TITLE',row_label_style:{align,font_size,font_family:'serif'},cells:[{kind:'empty',caption:'Caption',caption_style:{align,font_size,font_family:'serif'}}]}]};
            const result=await composeBoardImage(board,{imageHeight:240,gap:0,aspectRatio:1,includeText:true});
            results[`${align}-${font_size}`]=await new Promise(resolve=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.readAsDataURL(result.blob)});
          }
          return results;
        }''')
        bounds={}
        for name,data in exports.items():
            im=Image.open(io.BytesIO(base64.b64decode(data.split(',')[1]))).convert('RGB')
            # Heading occupies the top 60px at both sizes; images below are blank white.
            crop=im.crop((0,0,im.width,60));box=ImageChops.difference(crop,Image.new('RGB',crop.size,'white')).getbbox()
            assert box;bounds[name]=box
        for size in [16,32]:
            assert bounds[f'left-{size}'][0]<12
            assert (bounds[f'center-{size}'][0]+bounds[f'center-{size}'][2])/2==pytest.approx(120,abs=3)
            assert bounds[f'right-{size}'][2]>225
        assert bounds['center-32'][3]-bounds['center-32'][1]>1.5*(bounds['center-16'][3]-bounds['center-16'][1])
        page.locator('#exportBoardBtn').click();page.locator('#exportIncludeText').check();expect(page.locator('#downloadBoardBtn')).to_be_enabled()
        with page.expect_download() as downloaded:page.locator('#downloadBoardBtn').click()
        downloaded.value.save_as(tmp_path/'formatted.png')
        assert (tmp_path/'formatted.png').stat().st_size>1000
        assert not errors,errors
        browser.close()
