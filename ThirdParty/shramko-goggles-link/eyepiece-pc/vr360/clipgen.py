"""Test clip for the 360 player: an equirect of 5 deg colour cells, a time marker and a 1 kHz beep each second.

Cells (72 x 36, as in tests/test_vr360_gl.py): luma Y = 16 + 3 * ix (longitude cell, 0 at the left edge),
Cb = 16 + 6 * iy (latitude cell, 0 at the top), Cr = 128. The time marker is a square in the top-left corner
(size width / 60) whose luma is 16 + 8 * floor(4 * t): it tells the frame time to a quarter second.
Audio: 48 kHz stereo, 1 kHz sine for the first 0.1 s of every second.
"""
import subprocess

CELLS_X, CELLS_Y = 72, 36


def cell_y(ix):
    return 16 + 3 * ix


def cell_u(iy):
    return 16 + 6 * iy


def marker_time(luma):
    """Frame time (start of its quarter second) from the marker luma."""
    return round((luma - 16) / 8.0) / 4.0


def clip_command(ffmpeg, out, width=3840, height=1920, seconds=6, fps=30, codec='h264'):
    m = max(16, width // 60) // 2 * 2
    graph = (
        'color=c=black:s=720x360:r={fps}:d={s},format=yuv444p,'
        "geq=lum='16+3*floor(X/10)':cb='16+6*floor(Y/10)':cr=128,"
        'scale={w}:{h}:flags=neighbor[cells];'
        'color=c=black:s={m}x{m}:r={fps}:d={s},format=yuv444p,'
        "geq=lum='16+8*floor(T*4)':cb=128:cr=128[mark];"
        '[cells][mark]overlay=0:0:shortest=1,format=yuv420p[v];'
        'sine=frequency=1000:sample_rate=48000:duration={s},'
        "volume='if(lt(mod(t\\,1)\\,0.1)\\,0.5\\,0)':eval=frame,aformat=channel_layouts=stereo[a]"
    ).format(fps=fps, s=seconds, w=width, h=height, m=m)
    if codec == 'hevc':
        venc = ['-c:v', 'libx265', '-preset', 'ultrafast', '-crf', '14', '-x265-params', 'log-level=error',
                '-tag:v', 'hvc1']
    else:
        venc = ['-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '12']
    return ([ffmpeg, '-hide_banner', '-nostdin', '-loglevel', 'error', '-y', '-filter_complex', graph,
             '-map', '[v]', '-map', '[a]'] + venc + ['-g', str(fps), '-c:a', 'aac', '-b:a', '128k', out])


def make_clip(ffmpeg, out, width=3840, height=1920, seconds=6, fps=30, codec='h264', timeout=600):
    p = subprocess.run(clip_command(ffmpeg, out, width, height, seconds, fps, codec), capture_output=True,
                       timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError('test clip failed: %s' % p.stderr.decode('utf-8', 'replace')[-400:])
    return out
