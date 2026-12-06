"""Optional subprocess provider for the built-in 3D emblem stage.
Only the operator chooses the Python executable; no client paths or scripts.
"""
import os
from pathlib import Path
import tempfile
import studio_blender_takes as takes
from studio_atomic_publish import publish_staged

FORMATS={'preview':(640,360),'720p':(1280,720),'1080p':(1920,1080)}
MOTIONS=('orbit','locked','push')
FINISHES=('steel','crimson','transform')
ROOT=Path(__file__).resolve().parent


def configured():
    exe=os.environ.get('SKELL_EMBLEM_PYTHON','')
    if not exe:return None
    exe=Path(exe);script=ROOT/'render_emblem_stage.py';art=ROOT/'static'/'skelly-skull.png'
    if not exe.is_absolute() or not exe.is_file() or any(not p.is_file() or p.is_symlink() for p in (script,art)):return None
    return exe,script,art


def render(framing,n,fmt,motion,finish,target,*,cancel=lambda:None,progress=lambda n:None):
    source=configured()
    if source is None:raise ValueError('Configure the optional 3D emblem Python runtime')
    if framing not in ('wide','medium','close','detail') or type(n) is not int or not 24<=n<=180 or fmt not in FORMATS or motion not in MOTIONS or finish not in FINISHES:raise ValueError('Invalid emblem take settings')
    exe,script,art=source;versions=[takes.digest(p) for p in (script,art,ROOT/'studio_emblem_mesh.py')]
    target=Path(target).absolute();w,h=FORMATS[fmt]
    if target.exists() or target.is_symlink():raise FileExistsError('Refusing to overwrite an emblem take')
    cancel();progress(5)
    with tempfile.TemporaryDirectory(prefix='.emblem-',dir=target.parent) as td:
        folder=Path(td)/'output'
        takes.run([exe,script,art,folder,'--width',w,'--height',h,'--frames',n,'--motion',motion,'--finish',finish,'--framing',framing],cancel,600)
        output=folder/'Emblem-Stage.mp4';takes.check(output,n,w,h)
        if [takes.digest(p) for p in (script,art,ROOT/'studio_emblem_mesh.py')]!=versions:raise ValueError('Emblem source changed during render')
        cancel();progress(95);publish_staged(output,target)
    return {'template':'builtin-emblem-stage','frames':n,'width':w,'height':h,'motion':motion,'finish':finish,'framing':framing,'engine':'vtk-egl','stage_sha256':versions[0],'artwork_sha256':versions[1],'mesh_sha256':versions[2]}
