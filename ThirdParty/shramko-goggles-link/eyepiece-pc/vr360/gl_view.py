"""GPU view renderer of the 360 player: equirect NV12 in, 1920x1080 NV12 view out (moderngl, OpenGL 3.3).

Same math as `view_math` (the rotation matrix comes from `view_math.rotation_matrix`, so the sign table lives in
one place). The source is two textures: Y (R8) and interleaved UV (RG8).

Output: ONE offscreen RGBA8 framebuffer of (W/4) x (H*3/2) whose bytes are exactly the NV12 frame:
rows 0..H-1 are the Y plane (each fragment = 4 luma pixels), rows H..H*3/2-1 the UV plane (each fragment = 2
chroma pairs U,V,U,V; a chroma sample is taken at the centre of its 2x2 luma block). One draw, one
`read_into` into a reused buffer. RGBA8 is the driver's fast readback format: on Intel UHD (lane PC) it reads
the same bytes about 3 times faster than separate R8 + RG8 targets (stage 2 measurement, lane Status).

Row order: the source row 0 (top of the equirect) is texture row t = 0, and the output row 0 (top of the view) is
framebuffer row y = 0, which `glReadPixels` returns first; so no flips anywhere.

No GL 3.3 or no moderngl: `GLView` raises `GLUnavailable` with one line; the desktop mode is not affected.
"""
import math
import os

from . import view_math as vm

OUT_W = 1920
OUT_H = 1080

# NV12 limited-range black (outside a 180 picture).
BLACK_Y = 16
BLACK_UV = 128

_VERT = """
#version 330
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

_FRAG = """
#version 330
uniform sampler2D tex_y;
uniform sampler2D tex_uv;
uniform mat3 rot;
uniform vec2 out_size;   // output (luma) size W, H
uniform float tan_half;  // tan(horizontal fov / 2)
uniform int mode180;     // 1 = 180 degree file
uniform int stereo;      // 0 none, 1 side-by-side (left half), 2 top-bottom (top half)
out vec4 frag;

const float PI = 3.14159265358979;

// Source (u, v) for the luma pixel coordinate px (pixel centre = +0.5); x < 0 means outside (black).
vec2 src_uv(vec2 px) {
    float x = (2.0 * px.x / out_size.x - 1.0) * tan_half;
    float y = (1.0 - 2.0 * px.y / out_size.y) * tan_half * out_size.y / out_size.x;
    vec3 d = normalize(rot * vec3(x, y, 1.0));
    float lon = atan(d.x, d.z);
    float lat = asin(clamp(d.y, -1.0, 1.0));
    float u;
    if (mode180 == 1) {
        if (abs(lon) > 0.5 * PI) return vec2(-1.0, 0.0);
        u = 0.5 + lon / PI;
    } else {
        u = fract(0.5 + lon / (2.0 * PI));
    }
    float v = 0.5 - lat / PI;
    if (stereo == 1) u *= 0.5;
    if (stereo == 2) v *= 0.5;
    return vec2(u, v);
}

float luma(vec2 px) {
    vec2 uv = src_uv(px);
    return uv.x < 0.0 ? 16.0 / 255.0 : texture(tex_y, uv).r;
}

vec2 chroma(vec2 px) {
    vec2 uv = src_uv(px);
    return uv.x < 0.0 ? vec2(128.0 / 255.0) : texture(tex_uv, uv).rg;
}

void main() {
    float fx = floor(gl_FragCoord.x);
    float fy = floor(gl_FragCoord.y);
    if (fy < out_size.y) {
        // Y plane: luma pixels 4*fx .. 4*fx+3 of row fy
        float py = fy + 0.5;
        float x0 = 4.0 * fx + 0.5;
        frag = vec4(luma(vec2(x0, py)), luma(vec2(x0 + 1.0, py)),
                    luma(vec2(x0 + 2.0, py)), luma(vec2(x0 + 3.0, py)));
    } else {
        // UV plane: chroma pixels 2*fx, 2*fx+1 of chroma row cy; centre of the 2x2 luma block
        float cy = fy - out_size.y;
        float py = 2.0 * cy + 1.0;
        frag = vec4(chroma(vec2(4.0 * fx + 1.0, py)), chroma(vec2(4.0 * fx + 3.0, py)));
    }
}
"""

_STEREO = {vm.STEREO_NONE: 0, vm.STEREO_SBS: 1, vm.STEREO_TB: 2}


class GLUnavailable(RuntimeError):
    """No moderngl or no OpenGL 3.3 context: 360 is refused with this one line."""


GPU_DEFAULT = 'default'     # the system's default GL adapter (Intel on an Optimus laptop)
GPU_DISCRETE = 'discrete'   # ask NVIDIA Optimus for the discrete GPU


def prefer_discrete_gpu():
    """Ask NVIDIA Optimus to give this process's OpenGL contexts to the discrete GPU.

    `SHIM_MCCOMPAT=0x800000001` is read when the NVIDIA OpenGL driver is loaded, that is at the first GL context
    of the process; setting it later has no effect. No registry, no driver setting changes. Returns True when it
    set the variable; the caller removes it (drop_discrete_hint) right after the first context exists, so that
    child processes (ffmpeg, ddagrab) never inherit it. No-op elsewhere (no Optimus, AMD, Intel only). Measured stage 2: Intel UHD -> RTX 3070 Laptop in-process.
    """
    if os.name == 'nt' and 'SHIM_MCCOMPAT' not in os.environ:
        os.environ['SHIM_MCCOMPAT'] = '0x800000001'
        return True
    return False


def drop_discrete_hint(ours):
    if ours:
        os.environ.pop('SHIM_MCCOMPAT', None)


def _import_moderngl():
    try:
        import moderngl
    except ImportError as e:
        raise GLUnavailable('360 player needs the moderngl library (%s)' % e) from None
    return moderngl


def _standalone_context(moderngl):
    try:
        return moderngl.create_standalone_context(require=330)
    except Exception as e:  # noqa: BLE001 - any driver error means: no GL 3.3 here
        raise GLUnavailable('360 player needs OpenGL 3.3, not available here (%s)'
                            % str(e).splitlines()[0][:160]) from None


def check_gl(gpu=GPU_DISCRETE):
    """Before anything is started (review t5a-s5 m4): import moderngl, create one OpenGL 3.3 context on the
    adapter the player uses and release it at once. Raises GLUnavailable with the player's own line; returns
    the GL_RENDERER name. The same discrete-GPU hint as GLView, so the first context of the process (which
    picks the driver) is on the player's adapter. Shaders and textures are not tried here."""
    ours = prefer_discrete_gpu() if gpu == GPU_DISCRETE else False
    try:
        ctx = _standalone_context(_import_moderngl())
    finally:
        drop_discrete_hint(ours)
    try:
        return ctx.info.get('GL_RENDERER', '?')
    finally:
        ctx.release()


def check_gl_child(conn, check=None):
    """Entry of the child process of the launcher's early check (review t5a-s5 m8): moderngl and glcontext keep
    the GIL while a driver hangs, so the limit is kept by the parent ending this process. Sends one answer:
    ('ok', GL_RENDERER), ('gl', GLUnavailable line) or ('err', first line of any other error). `check` is the
    function to run (default check_gl; tests pass their own module-level function)."""
    try:
        try:
            conn.send(('ok', (check or check_gl)()))
        except GLUnavailable as e:
            conn.send(('gl', str(e)))
        except BaseException as e:  # noqa: BLE001 - every failure is one answer to the parent
            conn.send(('err', (str(e).splitlines() or [repr(e)])[0][:160]))
    finally:
        conn.close()


def nv12_size(w, h):
    return w * h * 3 // 2


class GLView:
    """Offscreen renderer. Use: upload_nv12(frame, w, h) when a new source frame is decoded (in the thread that
    owns the view), then render(pose) + read_into(buf) for every output frame (the newest pose each time)."""

    def __init__(self, width=OUT_W, height=OUT_H, ctx=None, gpu=GPU_DEFAULT):
        if width % 4 or height % 2:
            raise ValueError('output width must be a multiple of 4 and height even (NV12 packed in RGBA8)')
        ours = prefer_discrete_gpu() if gpu == GPU_DISCRETE else False
        try:
            self._mgl = _import_moderngl()
            self.ctx = ctx or _standalone_context(self._mgl)
        finally:
            drop_discrete_hint(ours)
        self.width, self.height = width, height
        self.renderer = self.ctx.info.get('GL_RENDERER', '?')
        self.prog = self.ctx.program(vertex_shader=_VERT, fragment_shader=_FRAG)
        self.prog['tex_y'].value = 0
        self.prog['tex_uv'].value = 1
        self.prog['out_size'].value = (float(width), float(height))
        self.vao = self.ctx.vertex_array(self.prog, [])
        self._out = self.ctx.texture((width // 4, height * 3 // 2), 4)
        self.fbo = self.ctx.framebuffer(color_attachments=[self._out])
        self.src_size = None
        self._tex_y = self._tex_uv = None

    # -- source -------------------------------------------------------------------------------------------------

    def upload_nv12(self, frame, w, h):
        """Upload one decoded NV12 frame (bytes-like, w*h*3/2 bytes) as the Y and UV source textures."""
        if w % 2 or h % 2:
            raise ValueError('source size must be even for NV12')
        mv = memoryview(frame)
        if mv.nbytes < nv12_size(w, h):
            raise ValueError('short NV12 frame: %d < %d bytes' % (mv.nbytes, nv12_size(w, h)))
        if self.src_size != (w, h):
            for t in (self._tex_y, self._tex_uv):
                if t is not None:
                    t.release()
            lin = (self._mgl.LINEAR, self._mgl.LINEAR)
            self._tex_y = self.ctx.texture((w, h), 1, alignment=1)
            self._tex_uv = self.ctx.texture((w // 2, h // 2), 2, alignment=1)
            for t in (self._tex_y, self._tex_uv):
                t.filter = lin
                t.repeat_x = True      # longitude wraps at the seam
                t.repeat_y = False     # latitude clamps at the poles
            self.src_size = (w, h)
        self._tex_y.write(mv[:w * h], alignment=1)
        self._tex_uv.write(mv[w * h:nv12_size(w, h)], alignment=1)

    # -- one output frame ---------------------------------------------------------------------------------------

    def render(self, pose, fov_deg=60.0, mode=vm.MODE_360, stereo=vm.STEREO_NONE):
        """Draw the view for pose = (yaw, pitch, roll) degrees (asynchronous; read_into waits for it)."""
        if self._tex_y is None:
            raise RuntimeError('no source frame uploaded')
        r = vm.rotation_matrix(*pose)
        # GLSL mat3 is column-major: column j = (r[0][j], r[1][j], r[2][j]).
        self.prog['rot'].value = tuple(r[i][j] for j in range(3) for i in range(3))
        self.prog['tan_half'].value = math.tan(math.radians(fov_deg) / 2.0)
        self.prog['mode180'].value = 1 if mode == vm.MODE_180 else 0
        self.prog['stereo'].value = _STEREO[stereo]
        self._tex_y.use(0)
        self._tex_uv.use(1)
        self.fbo.use()
        self.vao.render(self._mgl.TRIANGLES, vertices=3)

    def read_into(self, buf):
        """Read the last rendered view as NV12 (rows top-down) into buf (bytearray / writable memoryview,
        at least width*height*3/2 bytes). Blocks until the GPU is done."""
        if memoryview(buf).nbytes < nv12_size(self.width, self.height):
            raise ValueError('buffer too small for NV12 %dx%d' % (self.width, self.height))
        self.fbo.read_into(buf, components=4, alignment=1)
        return buf

    def new_buffer(self):
        return bytearray(nv12_size(self.width, self.height))

    def release(self):
        for o in (self.vao, self.fbo, self._out, self._tex_y, self._tex_uv, self.prog):
            if o is not None:
                o.release()
        self.ctx.release()
