"""Conservative FCP7 XML rough-cut interchange using original, 30fps media.
Unsupported processing is reported, not silently represented as equivalent.
"""
import json
from fractions import Fraction
import math
from pathlib import Path
import subprocess
import xml.etree.ElementTree as ET


def probe(asset):
    p=Path(asset['path'])
    if not p.is_file() or p.is_symlink():raise ValueError('Interchange media missing')
    before=p.stat()
    try:
        streams=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-of','json',str(p.resolve())],timeout=20))['streams']
        v=next((s for s in streams if s.get('codec_type')=='video'),None)
        if v is not None:
            v['skell_clock_verified']=False
            if v.get('avg_frame_rate')=='30/1' and v.get('r_frame_rate')=='30/1' and str(v.get('nb_frames','')).isdigit() and 1<=int(v['nb_frames'])<=54000:
                raw=subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_packets','-show_entries','packet=pts','-of','json',str(p.resolve())],timeout=60)
                if len(raw)<=8_000_000:
                    pts=sorted(int(x['pts']) for x in json.loads(raw)['packets']);tick=Fraction(v['time_base'])
                    # Packet order may differ from display order; require one packet/frame and bounded tick rounding.
                    v['skell_clock_verified']=len(pts)==int(v['nb_frames']) and pts[0]==0 and tick>0 and tick<=Fraction(1,1000) and all(abs(t*tick-Fraction(i,30))<=tick/2 for i,t in enumerate(pts))
    except (subprocess.SubprocessError,KeyError,ValueError,TypeError,IndexError,ZeroDivisionError) as exc:raise ValueError('Cannot probe interchange media') from exc
    after=p.stat()
    if (before.st_size,before.st_mtime_ns,before.st_ino)!=(after.st_size,after.st_mtime_ns,after.st_ino):raise ValueError('Interchange media changed during inspection')
    return streams


def export(state,assets,*,width=1280,height=720,name='Skell Motion',inspect=probe):
    if type(width) is not int or type(height) is not int or min(width,height)<16 or max(width,height)>3840:raise ValueError('Invalid interchange size')
    total=state['base']['frames'];cache={};files={};manifest=[];warnings=[]
    def node(parent,tag,value=None,**attrs):
        e=ET.SubElement(parent,tag,attrs)
        if value is not None:e.text=str(value)
        return e
    def rate(parent):
        r=node(parent,'rate');node(r,'timebase',30);node(r,'ntsc','FALSE')
    def source(key,kind,off,n):
        a=assets[key]
        if key not in cache:cache[key]=inspect(a)
        ss=cache[key];streams=[s for s in ss if s.get('codec_type')==kind]
        if not streams:raise ValueError('Missing source stream: '+key)
        s=streams[0]
        try:
            duration=float(s.get('duration',a['duration']));start=float(s.get('start_time',0))
        except (ValueError,TypeError) as exc:raise ValueError('Unclear source timing: '+key) from exc
        if not math.isfinite(duration) or not math.isfinite(start) or abs(start)>.001:raise ValueError('Normalize source start timestamps before XML export: '+key)
        count=math.floor(duration*30+1e-6)
        if kind=='video':
            if s.get('avg_frame_rate')!='30/1' or s.get('r_frame_rate')!='30/1' or not s.get('skell_clock_verified'):raise ValueError('Normalize video to 30fps before editable XML export: '+key)
            try:count=min(count,int(s['nb_frames']))
            except (ValueError,KeyError,TypeError):raise ValueError('Source frame count unavailable: '+key)
            if any(float(x.get('rotation',0))!=0 for x in s.get('side_data_list',[])):raise ValueError('Normalize rotated source before XML export: '+key)
        if type(off) is not int or type(n) is not int or off<0 or n<1 or off+n>count:raise ValueError('Interchange range exceeds source stream: '+key)
        return s
    root=ET.Element('xmeml',version='5');seq=node(root,'sequence',id='sequence-1');node(seq,'name',name[:100]);node(seq,'duration',total);rate(seq)
    media=node(seq,'media');video=node(media,'video');fmt=node(video,'format');sample=node(fmt,'samplecharacteristics');rate(sample);node(sample,'width',width);node(sample,'height',height);node(sample,'pixelaspectratio','square');node(sample,'fielddominance','none')
    audio=node(media,'audio');node(audio,'numOutputChannels',2)
    def clip(track,key,kind,at,n,off,role):
        s=source(key,kind,off,n);ident='clip-'+str(len(manifest)+1);a=assets[key];c=node(track,'clipitem',id=ident);node(c,'name',key);node(c,'enabled','TRUE');node(c,'duration',n);rate(c)
        for k,v in [('start',at),('end',at+n),('in',off),('out',off+n)]:node(c,k,v)
        if key not in files:
            fid='file-'+str(len(files)+1);files[key]=fid;f=node(c,'file',id=fid);node(f,'name',Path(a['path']).name);node(f,'pathurl',Path(a['path']).resolve().as_uri().replace('file:///','file://localhost/',1));rate(f);node(f,'duration',math.floor(a['duration']*30+1e-6));fm=node(f,'media')
            for typ in ('video','audio'):
                st=next((x for x in cache[key] if x.get('codec_type')==typ),None)
                if st is None:continue
                e=node(fm,typ);sc=node(e,'samplecharacteristics')
                if typ=='video':rate(sc);node(sc,'width',st['width']);node(sc,'height',st['height']);node(sc,'pixelaspectratio','square');node(sc,'fielddominance','none')
                else:node(sc,'samplerate',st.get('sample_rate',48000));node(e,'channelcount',st.get('channels',2))
        else:node(c,'file',id=files[key])
        st=node(c,'sourcetrack');node(st,'mediatype',kind);node(st,'trackindex',1)
        manifest.append({'clip':ident,'asset':key,'kind':kind,'role':role,'start':at,'end':at+n,'in':off,'out':off+n})
    vtrack=node(video,'track');atrack=node(audio,'track');cursor=0
    for p in state['base']['pieces']:
        n=p['length'];clip(vtrack,p['asset'],'video',cursor,n,p['start'],'base-picture')
        if p['audio']:clip(atrack,p['audio'],'audio',cursor,n,p['audio_start'],'base-audio')
        cursor+=n
    if cursor!=total:raise ValueError('Interchange clock mismatch')
    for x in state['layers']:
        kind=x['kind'];ident=x['id']
        if kind=='visual':
            clip(node(video,'track'),x['asset'],'video',x['at'],x['length'],x['offset'],ident)
            if 'camera' in x or 'effects' in x or x.get('fade') or x.get('fade_in') or x.get('fade_out'):warnings.append(ident+': camera, finishing and fades require native render')
        elif kind in ('music','stem'):
            clip(node(audio,'track'),x['asset'],'audio',x['at'],x['length'],x['offset'],ident)
            if x['gain']!=1 or x.get('duck') or x.get('fade_in') or x.get('fade_out'):warnings.append(ident+': gain, ducking and fades require native render')
        else:warnings.append(ident+': '+kind+' not transferred; render in Skell Motion')
    if state['transitions']:warnings.append('Dip transitions are not transferred')
    warnings.extend(['Original source files must be accessible or relinked on the editing workstation. Source video must be normalized 30fps; mixed-rate and variable-rate conform is not guaranteed.','Audio channel routing, limiter, picture scaling, color and caption finishing require conform review against a native reference export.'])
    ET.indent(root,space='  ')
    xml='<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n'+ET.tostring(root,encoding='unicode')+'\n'
    return {'xml':xml,'report':{'schema':1,'format':'FCP7 XML v5 rough cut','fps':30,'frames':total,'clips':manifest,'warnings':warnings,'native_state':{k:v for k,v in state.items() if k!='media'}}}
