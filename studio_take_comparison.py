"""Bounded actual-frame evidence for shot alternatives; no identity inference."""
import io
import math
from pathlib import Path
import subprocess
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from studio_media_probe import stamp
from studio_production_review import picture_metrics
from studio_appearance_review import review as appearance_review

W,H,FPS=240,135,8


def decode(path,offset,length=None):
    args=['ffmpeg','-v','error','-nostdin','-threads','1','-ss',f'{offset/30:.9f}','-i',str(Path(path).resolve()),'-map','0:v:0','-an']
    scale=f'scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1'
    if length is None:args+=['-frames:v','1','-vf',scale]
    else:args+=['-vf',f'fps={FPS},'+scale,'-t',f'{length/30:.9f}','-frames:v',str(math.ceil(length*FPS/30))]
    try:raw=subprocess.check_output([*args,'-pix_fmt','rgb24','-f','rawvideo','-threads','1','-'],timeout=20)
    except (OSError,subprocess.SubprocessError) as exc:raise ValueError('Cannot decode comparison footage') from exc
    stride=W*H*3
    if not raw or len(raw)%stride:raise ValueError('Invalid comparison frames')
    frames=np.frombuffer(raw,np.uint8).reshape(-1,H,W,3)
    if length is None:
        if len(frames)!=1:raise ValueError('Invalid reference frame')
    elif abs(len(frames)-length*FPS/30)>1.01:raise ValueError('Incomplete take coverage')
    return frames


def compare(saved,assets,shot_id,version,*,cancel=lambda:None):
    shot=next((s for s in saved['shots'] if s['id']==shot_id),None)
    if shot is None or not 1<=len(shot['takes'])<=8:raise ValueError('Register alternate takes before comparing')
    refs={r['id']:r for r in saved['references']};assigned=[refs[k] for k in shot['references']]
    if len(assigned)>12:raise ValueError('Too many comparison references')
    count=len(shot['takes']);ref_rows=math.ceil(len(assigned)/3)
    sheet=Image.new('RGB',(3*W+24,(ref_rows+count)*(H+44)+16),(17,25,20));draw=ImageDraw.Draw(sheet)
    try: font=ImageFont.load_default(size=14)
    except TypeError: font=ImageFont.load_default()  # Pillow < 10.1
    checked=[];results=[];reference_frames=[];take_frames=[]
    def read(row,length=None):
        cancel();asset=assets[row['asset']];path=asset['path'];before=stamp(path)
        if version(assets,row['asset'],row['offset'],row['length'])!=row['version']:raise ValueError('Comparison source changed')
        frames=decode(path,row['offset'],length)
        if stamp(path)!=before or version(assets,row['asset'],row['offset'],row['length'])!=row['version']:raise ValueError('Comparison source changed during decode')
        checked.append((row,before));return frames
    def cell(frame,col,y):sheet.paste(Image.fromarray(frame),(6+col*(W+6),y+24))
    for i,r in enumerate(assigned):
        f=read(r)[0];reference_frames.append((r,f));y=8+(i//3)*(H+44);col=i%3
        draw.text((6+col*(W+6),y+5),f'Reference {i+1} / {r["kind"]}',fill=(215,236,220),font=font);cell(f,col,y)
    for i,t in enumerate(shot['takes']):
        n=t['length']
        if not 24<=n<=180 or n!=shot['end']-shot['start']:raise ValueError('Invalid take clock')
        frames=read(t,n);report=picture_metrics(frames,FPS,duration=n/30);y=8+(ref_rows+i)*(H+44)
        q=t['quality'];label='unqualified' if q is None else f'quality {q:.2f}'
        draw.text((6,y+5),f'Take {t["id"]} / {label}'+(' / selected' if shot['selected']==t['id'] else ''),fill=(215,236,220),font=font)
        indexes=[min(len(frames)-1,int(len(frames)*p)) for p in (1/6,.5,5/6)]
        take_frames.append((t['id'],[frames[j].copy() for j in indexes]))
        for col,j in enumerate(indexes):
            cell(frames[j],col,y);draw.text((6+col*(W+6),y+H+26),f'{j/FPS:.3f}s',fill=(175,193,180),font=font)
        results.append({'id':t['id'],'quality':q,'selected':shot['selected']==t['id'],**report})
    appearance=appearance_review(reference_frames,take_frames,cancel=cancel)
    for row,before in checked:
        if stamp(assets[row['asset']]['path'])!=before or version(assets,row['asset'],row['offset'],row['length'])!=row['version']:raise ValueError('Comparison source changed')
    cancel();buffer=io.BytesIO();sheet.save(buffer,format='JPEG',quality=88,optimize=True)
    return {'takes':results,'appearance':appearance,'references':[{'name':r['name'],'kind':r['kind']} for r in assigned],'image':buffer.getvalue(),'notice':'Decoded reference and take frames, plus sampled technical flags. Dark scenes and still holds may be intentional. No identity or artistic consistency score.'}
