"""Small, version-keyed actual picture preview for verified generated media."""
from functools import lru_cache
import subprocess
from studio_media_probe import stamp


@lru_cache(maxsize=48)
def _decode(version, frame):
    raw=subprocess.check_output(['ffmpeg','-v','error','-nostdin','-threads','1','-ss',f'{frame/30:.9f}',
        '-i',version[0],'-map','0:v:0','-frames:v','1','-an','-vf',
        'scale=960:540:force_original_aspect_ratio=decrease,setsar=1','-threads','1','-c:v','mjpeg','-q:v','3','-f','image2pipe','-'],timeout=15)
    if not 4<=len(raw)<=2_000_000 or not raw.startswith(b'\xff\xd8') or not raw.endswith(b'\xff\xd9'):
        raise ValueError('Invalid decoded take poster')
    return raw


def poster(path, frames):
    if type(frames) is not int or not 24<=frames<=180:raise ValueError('Invalid take clock')
    version=stamp(path)
    try:raw=_decode(version,frames//2)
    except (OSError,subprocess.SubprocessError) as exc:raise ValueError('Cannot decode take poster') from exc
    if stamp(path)!=version:raise ValueError('Generated media changed during poster decode')
    return raw
