"""Explicit operator-runtime proof. No fixture HTTP server or model download."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import time
import pytest
from PIL import Image, ImageDraw
import studio_comfy_takes as comfy
import studio_blender_takes as registry
from studio_generated_quality import assess


@pytest.mark.skipif(os.getenv('SKELL_REQUIRE_COMFY_GENERATION')!='1',reason='Explicit local ComfyUI model/runtime required')
def test_real_configured_generation_and_registry(tmp_path):
    name=os.getenv('SKELL_COMFY_PROOF_TEMPLATE','')
    recipe=next((x for x in comfy.catalog(versions=True) if x['id']==name),None)
    assert recipe is not None,'Configure the installed proof workflow'
    preflight=comfy.check_runtime(name)
    assert preflight['status']=='compatible',preflight
    # Original, synthetic prop/set reference frames, never private media.
    refs=[]
    for i in range(recipe['references']):
        im=Image.new('RGB',(384,216),(14,20,25));draw=ImageDraw.Draw(im)
        draw.rectangle((132,60,252,166),fill=(55,75,62),outline=(140,210,125),width=6)
        draw.ellipse((164+i*5,82,220+i*5,138),fill=(180,205,178))
        buf=io.BytesIO();im.save(buf,format='PNG');refs.append(buf.getvalue())
    frames=24;target=tmp_path/'take.mp4';started=time.monotonic()
    settings=comfy.render(name,'A cinematic dark stage with an illuminated metallic geometric prop, restrained camera movement.',53,frames,refs,target,expected_version=recipe['sha256'])
    assert settings['reference_sha256']==[hashlib.sha256(p).hexdigest() for p in refs]
    assert settings['engine']=='comfyui-local'
    score=assess(target,0,frames)
    assert score is not None,'Decoded generated footage did not meet technical picture gate'
    key=registry.publish(tmp_path,target,settings,1,[f'ref-{i}' for i in range(len(refs))],provider='comfy')
    item=registry.assets(tmp_path,provider='comfy')[key]
    assert item['duration']==frames/30 and item['comfy_take']['settings']==settings
    proof=Path(os.getenv('SCENE_PROOF_DIR','scene-proof'));proof.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(target,proof/'r53-configured-comfy-take.mp4')
    (proof/'r53-configured-comfy-proof.json').write_text(json.dumps({'settings':settings,'quality':score,'seconds':round(time.monotonic()-started,3),'scope':'Configured loopback provider, real decoded/conformed output and registry. Operator runtime provenance required; not semantic identity proof.'},indent=2),encoding='utf-8')
