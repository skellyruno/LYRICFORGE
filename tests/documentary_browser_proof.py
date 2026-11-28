"""Actual local app + Chromium, real upload/proposal/apply/undo/render/download."""
from pathlib import Path
import json,os,subprocess,sys,time
from playwright.sync_api import sync_playwright

ROOT=Path.cwd()
PID='a'*32
DATA=ROOT/'documentary-ui-workspace'
OUT=ROOT/'documentary-ui-evidence'

def main():
    DATA.mkdir(exist_ok=True);OUT.mkdir(exist_ok=True)
    folder=DATA/PID;folder.mkdir(exist_ok=True)
    src=folder/'source.mp4';clip=OUT/'fixture.mp4'
    def ff(*args):subprocess.run(['ffmpeg','-v','error','-y',*map(str,args)],check=True,timeout=90)
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=12','-f','lavfi','-i','sine=f=440:r=48000:d=12','-c:v','libx264','-threads','1','-c:a','aac',src)
    ff('-f','lavfi','-i','testsrc2=s=320x180:r=30:d=6','-c:v','libx264','-threads','1',clip)
    (folder/'project.json').write_text(json.dumps({'id':PID,'kind':'clip_source','status':'ready','title':'Documentary QA','source_file':'source.mp4','duration':12.,'original_words':[{'text':'record','start':3.,'end':3.3},{'text':'stylus','start':3.3,'end':3.6}],'clip_suggestions':[],'settings':{}}))
    with (OUT/'server.log').open('w') as log:
        p=subprocess.Popen([sys.executable,'-m','uvicorn','server:app','--host','127.0.0.1','--port','8765'],env={**os.environ,'LYRICFORGE_DATA':str(DATA)},stdout=log,stderr=log)
        try:
            import urllib.request
            for i in range(60):
                try:
                    with urllib.request.urlopen('http://127.0.0.1:8765/health',timeout=1) as response:
                        if response.status==200:break
                except OSError:pass
                if p.poll() is not None:raise RuntimeError('Server exited')
                time.sleep(.5)
            else:raise RuntimeError('Server startup timeout')
            with sync_playwright() as pw:
                browser=pw.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[]
                page.on('pageerror',lambda exc:errors.append(str(exc)))
                page.goto('http://127.0.0.1:8765/',wait_until='domcontentloaded')
                page.wait_for_function('Boolean(window.SkellyClips)')
                page.evaluate('(id)=>window.SkellyClips.open(id,true)',PID)
                page.locator('#clipReadyStep').wait_for(state='visible')
                panel=page.locator('#sequencePanel');panel.locator('summary').first.click()
                page.locator('#seqDocumentary').wait_for(state='visible');page.wait_for_function('!document.getElementById("seqDocumentary").disabled')
                details=panel.locator('details').filter(has=page.locator('#seqFootageFile'));details.locator('summary').click()
                page.locator('#seqFootageFile').set_input_files(str(clip))
                for key,val in [('Title','Record stylus'),('Creator','Generated QA fixture'),('Tags','record, stylus'),('Context','Illustrative test clip, not archival'),('In','1'),('Out','5')]:
                    page.locator('#seqFootage'+key).fill(val)
                page.locator('#seqFootageConfirm').check()
                details.screenshot(path=str(OUT/'documentary-form-desktop.png'))
                with page.expect_response(lambda r:r.url.endswith('/sequence/footage') and r.request.method=='POST') as resp:
                    page.locator('#seqFootageUpload').click()
                assert resp.value.status==200,resp.value.text();ident=resp.value.json()['id']
                page.wait_for_function('(id)=>Array.from(document.getElementById("seqAsset").options).some(o=>o.value===id)',arg=ident)
                page.locator('#seqDocumentary').click()
                page.locator('#seqSuggestions').get_by_role('button',name='Apply',exact=True).wait_for(timeout=30000)
                assert 'Record stylus' in page.locator('#seqSuggestions').inner_text()
                page.locator('#seqSuggestions').screenshot(path=str(OUT/'documentary-proposal.png'))
                page.locator('#seqSuggestions').get_by_role('button',name='Apply',exact=True).click()
                base='http://127.0.0.1:8765/api/projects/'+PID+'/sequence'
                def get():
                    return page.request.get(base).json()
                page.wait_for_function('!document.getElementById("seqUndo").disabled')
                s=get();assert s['revision']==1 and s['state']['layers'][0]['asset']==ident
                page.locator('#seqUndo').click();page.wait_for_function('!document.getElementById("seqRedo").disabled')
                assert get()['state']['layers']==[]
                page.locator('#seqRedo').click();page.wait_for_function('!document.getElementById("seqUndo").disabled')
                assert get()['state']['layers'][0]['asset']==ident
                page.set_viewport_size({'width':960,'height':623})
                details.locator('summary').scroll_into_view_if_needed()
                details.screenshot(path=str(OUT/'documentary-form-compact.png'))
                page.locator('#seqFootageUpload').scroll_into_view_if_needed()
                assert page.locator('#seqFootageUpload').is_visible()
                page.screenshot(path=str(OUT/'documentary-compact-action-visible.png'))
                overflow=details.evaluate('(e)=>e.scrollWidth-e.clientWidth')
                assert overflow<=2,overflow
                page.locator('#seqEncoder').select_option('cpu')
                page.locator('#seqRender').click()
                link=page.locator('#seqOutput').get_by_text('Download footage credits',exact=True);link.wait_for(timeout=120000)
                from urllib.parse import urljoin
                credits=page.request.get(urljoin(page.url,link.get_attribute('href'))).json()
                assert credits['footage'][0]['credit']['title']=='Record stylus'
                assert credits['footage'][0]['source_start_frame']>=30
                page.locator('#seqOutput').screenshot(path=str(OUT/'documentary-export.png'))
                (OUT/'result.json').write_text(json.dumps({'passed':True,'source_project':PID,'asset':ident,'credits':credits,'browser_errors':errors,'compact_overflow_px':overflow},indent=2))
                browser.close()
        finally:p.terminate();p.wait(timeout=15)
if __name__=='__main__':main()
