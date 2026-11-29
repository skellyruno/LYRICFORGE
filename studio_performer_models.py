"""Immutable metadata for optional Apache-2.0 OpenCV Zoo model pack."""
from pathlib import Path
import hashlib,os
PIN='48b10fa505aeb51fbd127fc60a5c660040e823b7'
MODELS={
  "person": {
    "folder": "person_detection_mediapipe",
    "name": "person_detection_mediapipe_2023mar.onnx",
    "sha256": "47fd5599d6fa17608f03e0eb0ae230baa6e597d7e8a2c8199fe00abea55a701f",
    "size": 11990159
  },
  "pose": {
    "folder": "pose_estimation_mediapipe",
    "name": "pose_estimation_mediapipe_2023mar.onnx",
    "sha256": "9d89c599319a18fb7d2e28451a883476164543182bafca5f09eb2cf767ed2f3f",
    "size": 5557238
  },
  "palm": {
    "folder": "palm_detection_mediapipe",
    "name": "palm_detection_mediapipe_2023feb.onnx",
    "sha256": "78ff51c38496b7fc8b8ebdb6cc8c1abb02fa6c38425c6848254cdaba57fcce7c",
    "size": 3905734
  },
  "hand": {
    "folder": "handpose_estimation_mediapipe",
    "name": "handpose_estimation_mediapipe_2023feb.onnx",
    "sha256": "db0898ae717b76b075d9bf563af315b29562e11f8df5027a1ef07b02bef6d81c",
    "size": 4099621
  },
  "mask": {
    "folder": "human_segmentation_pphumanseg",
    "name": "human_segmentation_pphumanseg_2023mar.onnx",
    "sha256": "552d8a984054e59b5d773d24b9b12022b22046ceb2bbc4c9aaeaceb36a9ddf24",
    "size": 6163938
  }
}
def verify(folder,key):
    row=MODELS[key];path=Path(folder)/row['name']
    if not path.is_file() or path.is_symlink() or path.stat().st_size!=row['size']:raise RuntimeError('Missing or invalid optional performer model: '+row['name'])
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    if h.hexdigest()!=row['sha256']:raise RuntimeError('Performer model checksum mismatch: '+row['name'])
    return path

def configured():
    root=os.getenv('SKELLYMOTION_PERFORMER_MODELS','')
    if not root:raise RuntimeError('Configure the optional verified performer model pack (SKELLYMOTION_PERFORMER_MODELS)')
    return Path(root).expanduser().resolve(strict=True)
