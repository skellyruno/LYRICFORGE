import io
import subprocess
import hashlib
from PIL import Image
import pytest
import studio_take_comparison as c


def fixture(tmp_path):
    assets={}
    for key,source in [('moving','testsrc2'),('black','color=black')]:
        p=tmp_path/(key+'.mp4');pattern=source+(':' if '=' in source else '=')+'s=160x90:r=30:d=4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',pattern,'-c:v','libx264','-threads','1',str(p)],check=True)
        assets[key]={'path':p}
    def version(a,key,off,n):return hashlib.sha256(a[key]['path'].read_bytes()).hexdigest()
    refs=[{'id':'ref','asset':'moving','offset':15,'length':1,'version':version(assets,'moving',0,1),'kind':'character','name':'Lead'}]
    takes=[{'id':i,'asset':key,'offset':0,'length':120,'version':version(assets,key,0,120),'quality':.8 if i==1 else None} for i,key in enumerate(assets,1)]
    saved={'references':refs,'shots':[{'id':1,'start':0,'end':120,'references':['ref'],'takes':takes,'selected':1}]}
    return saved,assets,version


def test_actual_frames_and_review(tmp_path):
    b,a,v=fixture(tmp_path);r=c.compare(b,a,1,v)
    assert len(r['takes'])==2 and r['references']==[{'name':'Lead','kind':'character'}]
    assert r['takes'][0]['selected'] and not r['takes'][0]['black_ranges']
    assert r['takes'][1]['black_ranges']==[[0.,4.]] and r['takes'][1]['still_ranges']
    image=Image.open(io.BytesIO(r['image']));assert image.size==(744,553)
    assert image.getpixel((50,60))!=image.getpixel((50,418))
    a['moving']['path'].write_bytes(b'changed')
    with pytest.raises(ValueError,match='changed'):c.compare(b,a,1,v)
