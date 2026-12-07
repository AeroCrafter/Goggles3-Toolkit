"""Windows capture backend: ddagrab first, gdigrab as the fallback (lane t2-a stage 6).

The candidate walk is the one `working_pipelines` had in 1.3 (grabber outer, encoder inner, GPU path of
each GPU encoder before its copy path, first grabber that works ends the walk). The argv is built by
`eyepiece_pc.encoder_command` (stages 2-4: one source-filter graph, zero-copy owner path, owner scale).
"""
from capture_base import SCALE_CPU, SCALE_GPU, SCALE_OWNER, CaptureBackend, Pipeline  # noqa: F401


class WindowsBackend(CaptureBackend):
    name = 'windows'

    def candidates(self, analysis):
        a = analysis
        encoders = [a.want_encoder] if a.want_encoder else a.encoders
        captures = [a.want_capture] if a.want_capture else a.captures
        if a.source == 'test':
            captures = ['test']
        found = False
        for capture in captures:
            for encoder in encoders:
                fps = a.software_fps if encoder == 'libx264' else 100
                if a.check_adapters and a.source != 'test' and not a.want_encoder \
                        and not a.encoder_possible(encoder):
                    a.log('  skip %-10s: no %s graphics adapter' % (encoder, getattr(a, 'vendors', {}).get(encoder, 'matching')))
                    continue
                if (a.try_gpu and capture == 'ddagrab' and a.source != 'test' and encoder in a.gpu_encoders
                        and a.gpu_capable):
                    ok, err = a.probe(capture, encoder, fps, True)
                    a.log('  try %-8s + %-10s on the screen\'s GPU (no copy): %s'
                          % (capture, encoder, ('ok (%s)' % err[:160] if err else 'ok') if ok
                             else 'no (%s)' % (err[:160] or 'failed')))
                    if ok:
                        found = True
                        yield Pipeline(capture, SCALE_GPU, encoder, monitor=a.display)
                        continue
                ok, err = a.probe(capture, encoder, fps, False)
                a.log('  try %-8s + %-10s: %s' % (capture, encoder, 'ok' if ok else 'no (%s)' % (err[:160] or 'failed')))
                if not ok and a.failed is not None:
                    a.failed.setdefault(capture, err or 'failed')
                if ok:
                    found = True
                    yield Pipeline(capture, SCALE_CPU, encoder, monitor=a.display)
            if found and not a.want_capture:
                return          # the first grabber that works is enough; the second is only a fallback

    def command(self, pipeline, options):
        import eyepiece_pc
        o = dict(options)
        return eyepiece_pc.encoder_command(
            o['ffmpeg'], o.get('source', 'desktop'), o['fps'], o['mbit'], pipeline.monitor, o['keyframe_s'],
            frames=o.get('frames', 0), encoder=pipeline.encoder, capture=pipeline.capture,
            out=o.get('out', 'pipe:1'), zoom=o.get('zoom', 1.0), x264_threads=o.get('x264_threads', 1),
            region=o.get('region'), pan_port=o.get('pan_port', 0), gpu_path=pipeline.gpu_path,
            owner_scale=pipeline.owner_scale, framing=pipeline.framing, stamp_epoch=o.get('stamp_epoch', 0))
