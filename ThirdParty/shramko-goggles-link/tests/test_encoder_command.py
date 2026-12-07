"""t2-a stage 2: the ddagrab command keeps the grabber from running ahead of the filter.

Measured on the test laptop (Intel iGPU owns the 2560x1440 screen, NVENC on the RTX, latprobe fake):
`-f lavfi -i ddagrab ... -vf hwdownload,scale` (product 1.3.2) queued frames in the lavfi demuxer's
demux->decode->filter queues: A (screen -> send) p95 409-417 ms. ddagrab as the source filter of ONE
-filter_complex graph is pulled by the encoder and skips desktop frames instead of queueing them:
A p95 60-72 ms. In ffmpeg 7 every filter graph runs in its own thread, so a second graph (`-vf`
next to the graph, or a second -filter_complex) would bring back a queue between threads; it is pinned
out here. `-filter_complex_threads 1` was measured worse (single-threaded CPU scale, A p95 91-105 ms)
and is not used.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'eyepiece-pc'))
import eyepiece_pc as ep_pc  # noqa: E402


def _cmd(**kw):
    args = dict(encoder='h264_nvenc', capture='ddagrab')
    args.update(kw)
    return ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 1, 1, **args)


def _graph(cmd):
    assert cmd.count('-filter_complex') == 1, cmd
    return cmd[cmd.index('-filter_complex') + 1]


def _assert_one_graph_no_demuxer(cmd):
    assert '-i' not in cmd, 'ddagrab must not be a demuxer input: %r' % cmd
    assert 'lavfi' not in cmd, cmd
    for opt in ('-vf', '-filter:v', '-filter', '-filter_script', '-filter_complex_script'):
        assert opt not in cmd, 'second filter graph %s: %r' % (opt, cmd)
    for opt in ('-filter_threads', '-filter_complex_threads'):
        assert opt not in cmd, cmd
    g = _graph(cmd)
    assert g.startswith('ddagrab=output_idx=1:framerate=100:'), g
    assert ';' not in g, 'one chain, one output: %r' % g
    assert g.count('ddagrab=') == 1 and g.endswith('[v]'), g
    assert cmd[cmd.index('-map') + 1] == '[v]', cmd


def test_stream_command_is_one_source_filter_graph():
    cmd = _cmd()
    _assert_one_graph_no_demuxer(cmd)
    g = _graph(cmd)
    assert ',hwdownload,format=bgra,scale=1920:1080:' in g, g
    assert g.index('hwdownload') < g.index('scale=') < g.index('pad=1920:1080') < g.index('format=nv12[v]')
    # train-1 rules stay: vfr (not passthrough), raw H.264 on stdout, packets flushed
    assert cmd[cmd.index('-fps_mode') + 1] == 'vfr'
    assert cmd[-3:] == ['-f', 'h264', 'pipe:1'] and '-flush_packets' in cmd


def test_probe_command_has_the_same_shape():
    cmd = _cmd(frames=6, out='null')
    _assert_one_graph_no_demuxer(cmd)
    assert cmd[cmd.index('-frames:v') + 1] == '6' and cmd[-3:] == ['-f', 'null', '-']


def test_every_encoder_and_zoom_keep_the_shape():
    for enc in ('h264_nvenc', 'h264_qsv', 'h264_amf', 'libx264'):
        _assert_one_graph_no_demuxer(_cmd(encoder=enc))
    g = _graph(_cmd(zoom=2.0))
    assert 'hwdownload,format=bgra,crop=iw/2:ih/2,scale=' in g, g


def _gpu(encoder, **kw):
    return _cmd(encoder=encoder, gpu_path=True, **kw)


def _assert_no_copy(cmd):
    """t2-a stage 3: the frame never leaves the GPU before the encoder."""
    _assert_one_graph_no_demuxer(cmd)
    g = _graph(cmd)
    assert 'hwdownload' not in g and 'hwupload' not in g, g
    assert 'bicubic' not in g and 'scale=' not in g.replace('_d3d11=', ''), 'CPU scale on the GPU path: %r' % g
    assert 'pad=' not in g, 'CPU pad on the GPU path: %r' % g
    assert (g.endswith('w=1920:h=1080:format=nv12[v]') or 'w=1920:h=1080:format=nv12:' in g
            or g.endswith('width=1920:height=1080:format=nv12[v]')), g
    return g


def test_intel_owner_zero_copy():
    cmd = _gpu('h264_qsv')
    g = _assert_no_copy(cmd)
    assert ',hwmap=derive_device=qsv,format=qsv,vpp_qsv=w=1920:h=1080:format=nv12:async_depth=1[v]' in g, g
    assert 'scale_qsv' not in g, 'scale_qsv has no async_depth (default 4 frames inside the VPP)'
    assert cmd[cmd.index('-async_depth') + 1] == '1' and cmd[cmd.index('-look_ahead') + 1] == '0'
    assert cmd[cmd.index('-low_delay_brc') + 1] == '1' and cmd[cmd.index('-low_power') + 1] == '1'
    assert cmd[cmd.index('-c:v') + 1] == 'h264_qsv'
    # zoom crops on the GPU (vpp_qsv crop), still no copy
    g = _assert_no_copy(_gpu('h264_qsv', zoom=2.0))
    assert 'vpp_qsv=cw=iw/2:ch=ih/2:w=1920:h=1080:' in g, g


def test_nvidia_owner_zero_copy():
    cmd = _gpu('h264_nvenc')
    g = _assert_no_copy(cmd)
    assert g.endswith(',scale_d3d11=width=1920:height=1080:format=nv12[v]'), g
    assert 'derive_device=cuda' not in g, 'FFmpeg 7.1 cannot derive CUDA from D3D11 (ENOSYS)'
    i = cmd.index('-c:v')
    assert cmd[i + 1:i + 5] == ['h264_nvenc', '-preset', 'p1', '-tune'] and cmd[i + 5] == 'ull'
    assert cmd[cmd.index('-delay') + 1] == '0' and cmd[cmd.index('-zerolatency') + 1] == '1'
    assert '-low_power' not in cmd
    # no GPU crop on this chain: zoom keeps the copy path
    assert 'hwdownload' in _graph(_gpu('h264_nvenc', zoom=2.0))


def test_amd_owner_zero_copy():
    cmd = _gpu('h264_amf')
    g = _assert_no_copy(cmd)
    assert g.endswith(',scale_d3d11=width=1920:height=1080:format=nv12[v]'), g
    assert cmd[cmd.index('-usage') + 1] == 'ultralowlatency' and '-low_power' not in cmd


def test_gpu_path_only_for_gpu_encoders_and_ddagrab():
    assert 'hwdownload' in _graph(_gpu('libx264'))
    assert '-low_power' not in _cmd(encoder='h264_qsv'), 'copy path keeps the old QSV args'
    cmd = _gpu('h264_qsv', capture='gdigrab')
    assert '-filter_complex' not in cmd and 'vpp_qsv' not in ' '.join(cmd)


def test_screen_16_9():
    assert ep_pc.screen_is_16_9(2560, 1440) and ep_pc.screen_is_16_9(1366, 768)
    assert not ep_pc.screen_is_16_9(3440, 1440) and not ep_pc.screen_is_16_9(1920, 1200)


def test_working_pipelines_takes_the_gpu_path_first(monkeypatch):
    calls = []

    def probe(ffmpeg, source, capture, encoder, fps, display, gpu_path=False):
        calls.append((capture, encoder, gpu_path))
        return (encoder == 'h264_qsv') if gpu_path else True, ('' if encoder == 'h264_qsv' else 'derive failed')
    probe.gpu_path_capable = True
    monkeypatch.setattr(ep_pc, 'probe', probe)
    monkeypatch.setattr(ep_pc, '_adapter_names', lambda: [])
    monkeypatch.setattr(ep_pc, 'ENCODERS', ['h264_nvenc', 'h264_qsv'])
    # the Windows grabbers on any runner (CI fix 17: on Linux CAPTURES is ['x11grab'], which has no GPU path)
    monkeypatch.setattr(ep_pc, 'CAPTURES', ['ddagrab', 'gdigrab'])
    gpu = set()
    got = list(ep_pc.working_pipelines('ffmpeg', 'desktop', 0, log=lambda m: None, gpu_paths=gpu))
    assert got == [('ddagrab', 'h264_nvenc'), ('ddagrab', 'h264_qsv')]
    assert gpu == {'h264_qsv'}
    # review B r2 N1: outside --web360 the nvenc GPU path is not probed at all (1.4.0's probe always failed)
    assert calls == [('ddagrab', 'h264_nvenc', False), ('ddagrab', 'h264_qsv', True)]


def test_stand_in_probe_is_never_asked_for_the_gpu_path(monkeypatch):
    monkeypatch.setattr(ep_pc, 'probe', lambda ffmpeg, source, capture, encoder, fps, display: (True, ''))
    monkeypatch.setattr(ep_pc, '_adapter_names', lambda: [])
    gpu = set()
    assert list(ep_pc.working_pipelines('ffmpeg', 'desktop', 0, 'h264_qsv', 'ddagrab', log=lambda m: None,
                                        gpu_paths=gpu)) == [('ddagrab', 'h264_qsv')]
    assert gpu == set()


def test_probe_gpu_path_refuses_a_wide_screen(monkeypatch):
    class R:
        returncode = 0
        stderr = b'[Parsed_ddagrab_0 @ 0] Opened dxgi output 0 with dimensions 3440x1440\n'
    seen = []
    monkeypatch.setattr(ep_pc.subprocess, 'run', lambda cmd, **k: seen.append(cmd) or R())
    ok, why = ep_pc.probe_gpu_path('ffmpeg', 'h264_qsv', 100, 0)
    assert not ok and '3440x1440 is not 16:9' in why
    assert seen[0][seen[0].index('-loglevel') + 1] == 'verbose' and 'vpp_qsv' in ' '.join(seen[0])
    R.stderr = b'Opened dxgi output 0 with dimensions 2560x1440\n'
    assert ep_pc.probe_gpu_path('ffmpeg', 'h264_qsv', 100, 0) == (True, '')


def test_fallback_grabber_unchanged():
    cmd = _cmd(capture='gdigrab')
    assert cmd[cmd.index('-f') + 1] == 'gdigrab' and '-vf' in cmd and '-filter_complex' not in cmd


def _owner(owner, **kw):
    return _cmd(owner_scale=owner, **kw)


def test_owner_scale_downloads_only_1080p_nv12():
    """t2-a stage 4: scale on the screen's owner, hwdownload the 1080p nv12 picture, encode elsewhere."""
    cmd = _owner('intel')
    _assert_one_graph_no_demuxer(cmd)
    g = _graph(cmd)
    assert g.endswith(',hwmap=derive_device=qsv,format=qsv,vpp_qsv=w=1920:h=1080:format=nv12:async_depth=1,'
                      'hwdownload,format=nv12[v]'), g
    assert g.index('vpp_qsv') < g.index('hwdownload') and g.count('hwdownload') == 1, g
    assert 'bgra' not in g and 'scale=' not in g and 'pad=' not in g, 'full-screen download or CPU scale: %r' % g
    assert cmd[cmd.index('-c:v') + 1] == 'h264_nvenc' and '-low_power' not in cmd
    assert cmd[cmd.index('-fps_mode') + 1] == 'vfr'


def test_owner_scale_nvidia_amd_owner_and_fallbacks():
    for owner in ('nvidia', 'amd'):
        g = _graph(_owner(owner, encoder='libx264'))
        assert g.endswith(',scale_d3d11=width=1920:height=1080:format=nv12,hwdownload,format=nv12[v]'), g
        assert 'bgra' not in g
    assert 'hwdownload,format=bgra,crop' in _graph(_owner('intel', zoom=2.0)), 'zoom keeps the copy path'
    assert '-filter_complex' not in _owner('intel', capture='gdigrab')
    assert 'bgra' in _graph(_owner('bogus')), 'unknown owner = copy path'


def _scale_d3d11_options(cmd):
    import re
    return [set(k.split('=')[0] for k in m.split(':'))
            for m in re.findall(r'scale_d3d11=([^,\[]*)', _graph(cmd))]


def test_scale_d3d11_uses_the_filter_option_names():
    """Stage L0: ffmpeg 9.1 names the options `width`/`height`; `w=` made every NVIDIA no-copy and owner
    probe fail with "Error applying option 'w' to filter 'scale_d3d11': Option not found"."""
    known = {'width', 'height', 'format'}
    cmds = [_gpu('h264_nvenc'), _gpu('h264_amf'), _owner('nvidia', encoder='libx264'),
            _owner('amd', encoder='libx264')]
    for cmd in cmds:
        opts = _scale_d3d11_options(cmd)
        assert opts and all(o <= known for o in opts), (opts, _graph(cmd))
    ff = os.environ.get('SHRAMKO_FFMPEG') or os.path.join(
        ROOT, 'installer-out', 'dist', 'ShramkoGogglesLink', '_internal', 'ffmpeg.exe')
    if os.path.isfile(ff):
        import subprocess
        out = subprocess.run([ff, '-hide_banner', '-h', 'filter=scale_d3d11'], capture_output=True,
                             text=True, timeout=20).stdout
        if 'scale_d3d11 AVOptions' in out:     # an ffmpeg without the filter: the probe falls back anyway
            for name in known:
                assert '\n   %s ' % name in out, (name, out)


def test_qsv_low_power_on_the_copy_paths_only_where_the_probe_opened_it(monkeypatch):
    """-low_power 1 (VDEnc) on the QSV copy paths too, but only after probe() encoded with it."""
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {})
    assert '-low_power' not in _cmd(encoder='h264_qsv')                    # nothing probed: as before
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {'ffmpeg': True})
    for kw in (dict(), dict(capture='gdigrab')):
        cmd = _cmd(encoder='h264_qsv', **kw)
        assert cmd.count('-low_power') == 1 and cmd[cmd.index('-low_power') + 1] == '1', kw
    assert _gpu('h264_qsv').count('-low_power') == 1                      # zero-copy: once, as before
    assert '-low_power' not in _cmd(encoder='h264_nvenc')
    assert '-low_power' not in ep_pc.encoder_command('ffmpeg', 'test', 100, 40, 1, 1, encoder='h264_qsv',
                                                     capture='test')
    assert '-low_power' not in _cmd(encoder='h264_qsv', qsv_low_power=False)
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {'other-ffmpeg': True})
    assert '-low_power' not in _cmd(encoder='h264_qsv')                    # the answer is per ffmpeg


def test_owner_scale_probe_takes_no_low_power_from_the_copy_path(monkeypatch):
    """probe_owner_scale has no low_power answer of its own: the copy path's answer must not reach it."""
    import subprocess
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {'ffmpeg': True})
    seen = []

    def run(cmd, **k):
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, b'', b'')
    monkeypatch.setattr(ep_pc.subprocess, 'run', run)
    assert ep_pc.probe_owner_scale('ffmpeg', 'h264_qsv', 'intel', 100, 0) == (True, '')
    assert len(seen) == 1 and '-low_power' not in seen[0], seen


def test_gpu_probe_keeps_the_line_that_says_why(monkeypatch):
    """A failed scale_d3d11 says why only in "Could not create the texture (80070057)": neither "error" nor
    "fail" is in it, and the probe used to drop it (RTX 5060 Ti, driver 621.47, FFmpeg 8.1.1)."""
    import subprocess
    err = (b'[Parsed_ddagrab_0 @ 0] Opened dxgi output 0 with dimensions 3840x2160\n'
           b'[Parsed_scale_d3d11_1 @ 0] Could not create the texture (80070057)\n'
           b'[vf#0:0 @ 0] Task finished with error code: -22 (Invalid argument)\n')
    monkeypatch.setattr(ep_pc.subprocess, 'run', lambda cmd, **k: subprocess.CompletedProcess(cmd, 1, b'', err))
    ok, why = ep_pc._probe_gpu_cmd(['ffmpeg', '-loglevel', 'error'])
    assert not ok and 'Could not create the texture (80070057)' in why, why
    assert 'Opened dxgi output' not in why


def test_qsv_probe_tries_low_power_first(monkeypatch):
    import subprocess
    monkeypatch.setattr(ep_pc, 'QSV_LOW_POWER', {})
    runs = []

    def run(cmd, outcome):
        runs.append('-low_power' in cmd)
        if outcome == 'timeout':
            raise subprocess.TimeoutExpired(cmd, 25)
        return subprocess.CompletedProcess(cmd, 0 if outcome == 'ok' else 1, b'', b'' if outcome == 'ok' else
                                           b'[h264_qsv @ 0] Error: low power mode unsupported')

    for first, second, want_ok, want_lp, want_runs in (
            ('ok', None, True, True, [True]),
            ('fail', 'ok', True, False, [True, False]),
            ('timeout', 'ok', True, False, [True, False]),    # a hung VDEnc init: the plain encoder still works
            ('timeout', 'timeout', False, False, [True, False])):   # no frames either way: QSV given up
        runs.clear()
        outcomes = iter([first, second])
        monkeypatch.setattr(ep_pc.subprocess, 'run', lambda cmd, **k: run(cmd, next(outcomes)))
        ok, _err = ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'h264_qsv', 100, 0)
        assert (ok, ep_pc.QSV_LOW_POWER['ffmpeg'], runs) == (want_ok, want_lp, want_runs)
    runs.clear()
    monkeypatch.setattr(ep_pc.subprocess, 'run', lambda cmd, **k: run(cmd, 'ok'))
    ep_pc.probe('ffmpeg', 'desktop', 'ddagrab', 'h264_nvenc', 100, 0)
    assert runs == [False]                                     # other encoders: one probe, unchanged
