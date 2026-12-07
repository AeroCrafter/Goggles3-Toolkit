"""Capture backend interface (T2 contract 6, lane t2-a stage 6).

A backend knows how to grab one platform's screen: which pipelines (grabber + scaler + encoder) may work
on this PC, in which order, and the ffmpeg argv of one of them. The sender walks `candidates`; the
Windows backend is `capture_win.WindowsBackend`; macOS and Linux still run the base code in
`eyepiece_pc.py` (train M moves macOS into `capture_mac.py` against this interface).
"""
import json
from dataclasses import asdict, dataclass

SCALE_CPU = ''            # copy path: hwdownload the full screen, bicubic on the CPU
SCALE_GPU = 'gpu'         # zero-copy on the GPU that owns the screen, encoded there (stage 3)
SCALE_OWNER = 'owner:'    # + 'intel' | 'nvidia' | 'amd': owner scales, 1080p nv12 downloaded (stage 4)


@dataclass(frozen=True)
class Pipeline:
    """One way to get the screen to H.264. Plain data, JSON-serialisable."""
    capture: str                    # 'ddagrab' | 'gdigrab' | 'avfoundation' | 'x11grab' | 'test'
    scale: str = SCALE_CPU          # SCALE_CPU, SCALE_GPU or SCALE_OWNER + vendor
    encoder: str = 'h264_nvenc'
    adapter_luid: str = ''          # '' = not pinned
    monitor: int = 0
    framing: str = 'annexb'         # 'annexb' | 'flv'

    def to_json(self):
        return json.dumps(asdict(self), sort_keys=True)

    @classmethod
    def from_json(cls, text):
        return cls(**json.loads(text))

    @property
    def gpu_path(self):
        return self.scale == SCALE_GPU

    @property
    def owner_scale(self):
        return self.scale[len(SCALE_OWNER):] if self.scale.startswith(SCALE_OWNER) else ''


class ProbeContext:
    """What a backend needs to decide on candidates, without importing the sender.

    probe(capture, encoder, fps, gpu_path) -> (ok, error text); encoder_possible(encoder) -> bool;
    gpu_capable: True when the zero-copy probe exists; software_fps: fps of libx264."""

    def __init__(self, source, display, probe, captures, encoders, want_encoder=None, want_capture=None,
                 log=print, failed=None, encoder_possible=None, gpu_capable=False, gpu_encoders=(),
                 software_fps=50, check_adapters=True, try_gpu=True):
        self.source = source
        self.display = display
        self.probe = probe
        self.captures = list(captures)
        self.encoders = list(encoders)
        self.want_encoder = want_encoder
        self.want_capture = want_capture
        self.log = log
        self.failed = failed
        self.encoder_possible = encoder_possible or (lambda encoder: True)
        self.gpu_capable = gpu_capable
        self.gpu_encoders = tuple(gpu_encoders)
        self.software_fps = software_fps
        self.check_adapters = check_adapters
        self.try_gpu = try_gpu


class CaptureBackend:
    """Protocol of a platform backend."""
    name = 'base'
    framing = 'annexb'

    def candidates(self, analysis):
        """Yield `Pipeline`s that really produce frames on this PC, best first (probes as it goes).

        `analysis` is a `ProbeContext`."""
        raise NotImplementedError

    def command(self, pipeline, options):
        """ffmpeg argv of `pipeline`. `options` is a dict: ffmpeg, source, fps, mbit, display,
        keyframe_s and the optional frames, out, zoom, x264_threads, region, pan_port, stamp_epoch."""
        raise NotImplementedError
