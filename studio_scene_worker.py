"""One bounded native preview context; retire it on timeout, idle or source change."""
import atexit
from functools import lru_cache
import os
import queue
import subprocess
import tempfile
import threading

LIMIT = 128
IDLE_SECONDS = 20
TIMEOUT = 25
_LOCK = threading.Lock()
_worker = None
_timer = None
_generation = 0


def _options():
    return {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}


@lru_cache(maxsize=16)
def supports_stream(signature):
    try:
        r = subprocess.run([signature[0], '--stream-probe'], capture_output=True, timeout=5, **_options())
        return r.returncode == 0 and r.stdout.strip() == b'SKELL_STREAM_V1'
    except subprocess.TimeoutExpired:
        return False


class Worker:
    def __init__(self, key):
        self.key = key
        backend, shader, _, w, h = key
        self.size = w * h * 3
        self.count = 0
        self.log = tempfile.TemporaryFile()
        self.frames = queue.Queue(maxsize=1)
        try:
            self.proc = subprocess.Popen([backend[0], shader[0], str(w), str(h), str(LIMIT), 'stream-v1'],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, **_options())
        except BaseException:
            self.log.close()
            raise
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self):
        try:
            while True:
                frame = self.proc.stdout.read(self.size)
                if len(frame) != self.size:
                    self.frames.put_nowait(None)
                    return
                self.frames.put_nowait(frame)
        except (OSError, ValueError, queue.Full):
            return

    def frame(self, payload):
        if len(payload) != 24:
            raise ValueError('Invalid native preview payload')
        self.proc.stdin.write(payload)
        self.proc.stdin.flush()
        try:
            frame = self.frames.get(timeout=TIMEOUT)
        except queue.Empty as exc:
            raise RuntimeError('Native preview worker timed out') from exc
        if frame is None:
            raise RuntimeError('Native preview worker stopped before completing the frame')
        self.count += 1
        return frame

    def close(self):
        try:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=.5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.reader.join(timeout=1)
        finally:
            self.proc.stdout.close()
            self.log.close()


def _retire():
    global _worker, _timer, _generation
    _generation += 1
    if _timer is not None:
        _timer.cancel()
        _timer = None
    if _worker is not None:
        worker, _worker = _worker, None
        worker.close()


def _idle(generation):
    with _LOCK:
        if generation == _generation:
            _retire()


def shutdown():
    with _LOCK:
        _retire()


def render(key, payload):
    """Return one raw frame or None for an older, one-shot-only executable."""
    global _worker, _timer, _generation
    with _LOCK:
        if not supports_stream(key[0]):
            _retire()
            return None
        if _worker is None or _worker.key != key or _worker.proc.poll() is not None:
            _retire()
            _worker = Worker(key)
        try:
            frame = _worker.frame(payload)
        except (OSError, RuntimeError, ValueError):
            _retire()
            raise
        if _worker.count >= LIMIT:
            _retire()
        else:
            if _timer is not None:
                _timer.cancel()
            _generation += 1
            _timer = threading.Timer(IDLE_SECONDS, _idle, args=(_generation,))
            _timer.daemon = True
            _timer.start()
        return frame


atexit.register(shutdown)
