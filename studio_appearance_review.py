"""Optional neural whole-frame appearance evidence for production references.

Uses the existing pinned DINOv2 CPU encoder. Never compares character identity,
faces, or body crops; location/look/prop scores are visual similarity only.
No threshold, automatic take selection, or model downloads.
"""
import os
import numpy as np
from studio_appearance_samples import SampleEncoder, temporal
from studio_reference_gallery import coverage

KINDS={'location','look','prop'}


def review(references,takes,*,model_root=None,cancel=lambda:None):
    selected=[(r,f) for r,f in references if r['kind'] in KINDS]
    if not selected:return {'status':'no_eligible_references','takes':[]}
    root=model_root or os.environ.get('SKELLYMOTION_OBJECT_MODELS')
    if not root:return {'status':'not_configured','takes':[]}
    if len(selected)>12 or not 1<=len(takes)<=8 or any(len(frames)!=3 for _,frames in takes):
        raise ValueError('Appearance evidence exceeds review budget')
    cancel()
    try:
        from studio_mv_object_memory import ObjectEncoder,SHA256
        encoder=ObjectEncoder(root)
    except Exception as exc:
        return {'status':'unavailable','takes':[],'notice':'Configured local appearance model could not be loaded: '+type(exc).__name__}
    # Decode pixels are RGB; the existing model expects BGR. Reuse identical
    # decoded samples only within this review, not across model versions/jobs.
    embed=SampleEncoder(lambda frame:encoder.embed(np.ascontiguousarray(frame[:,:,::-1])))
    gallery=[];rows=[]
    for r,frame in selected:
        cancel()
        try:gallery.append(embed(frame))
        except Exception as exc:return {'status':'inference_failed','takes':[],'notice':'Reference encoding failed: '+type(exc).__name__}
    ref=np.stack(gallery)
    for ident,frames in takes:
        vectors=[]
        for frame in frames:
            cancel()
            try:vectors.append(embed(frame))
            except Exception as exc:return {'status':'inference_failed','takes':[],'notice':'Take encoding failed: '+type(exc).__name__}
        scores=np.clip(np.stack(vectors)@ref.T,-1.,1.)
        rows.append({'id':ident,'temporal':temporal(vectors),'gallery':coverage(scores,[r for r,_ in selected]),'references':[{'id':r['id'],'kind':r['kind'],'name':r['name'],'median':round(float(np.median(scores[:,i])),4),'minimum':round(float(np.min(scores[:,i])),4)} for i,(r,_) in enumerate(selected)]})
    cancel()
    return {'status':'sampled','model_sha256':SHA256,'samples_per_take':3,'sample_statistics':embed.statistics(),'takes':rows,
            'notice':'DINOv2 whole-frame reference and adjacent-sample cosine similarity. Multiple views of the same assigned reference kind also report the best matching view per sample. Motion, cuts and lighting may change scores; not identity, object detection, continuity probability or artistic quality. No selection changed.'}
