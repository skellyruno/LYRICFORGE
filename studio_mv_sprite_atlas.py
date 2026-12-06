"""Explicitly supplied frame atlas, not generated character motion.
Row-major transparent PNG cells, fixed registration and one frame per output tick.
"""
from pathlib import Path
from PIL import Image


def atlas_frames(path, columns, rows, frames, *, folder=None, cancel=lambda:None):
    if any(type(v) is not int for v in (columns,rows,frames)) or not (1<=columns<=12 and 1<=rows<=12 and 6<=frames<=120 and columns*rows==frames):
        raise ValueError('Animated atlas needs one tile per shot frame')
    path=Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size>8*1024*1024:raise ValueError('Invalid sprite atlas')
    files=[];registration=None
    with Image.open(path) as im:
        w,h=im.size
        if im.format!='PNG' or getattr(im,'n_frames',1)!=1 or max(w,h)>2048 or w%columns or h%rows or min(w//columns,h//rows)<16:raise ValueError('Sprite atlas needs evenly sized PNG tiles of at least 16 pixels')
        im=im.convert('RGBA');tw,th=w//columns,h//rows
        for i in range(frames):
            cancel();x,y=i%columns*tw,i//columns*th;tile=im.crop((x,y,x+tw,y+th));a=tile.getchannel('A');bounds=a.point(lambda v:255 if v>4 else 0).getbbox()
            if bounds is None or a.getextrema()[0]==255 or sum(a.histogram()[5:])<16:raise ValueError('Every sprite tile needs visible transparent artwork')
            if registration is None:registration=bounds
            else:registration=(min(registration[0],bounds[0]),min(registration[1],bounds[1]),max(registration[2],bounds[2]),max(registration[3],bounds[3]))
            if folder is not None:
                p=Path(folder)/f'sprite-{i:03d}.png';tile.save(p,format='PNG');files.append(str(p))
    return files,list(registration)
