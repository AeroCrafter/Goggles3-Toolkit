# T5 360 video, YouTube 360, DeoVR (outline)

Requirement: R24 (plus the goggles-side idle dim deferred from R18).

Facts (360 recon): head pose already reaches the PC at 100 Hz (`EP_POSE`, forwarded to opentrack UDP
4242). Both eyes of Goggles 3 get the same 1920x1080 picture from one display output on our path, so
3D is shown as mono (left eye) until it is understood how DJI's own player switches to SBS. DeoVR has
no public player API for pose; their TCP API (23554) takes path, time and speed only. A CPU prototype of
the equirectangular renderer passed its self-test (yaw/pitch error <= 2.6 deg, a pose-ignoring renderer
fails with 92.5 deg) but needs 137 ms/frame: the product renders on the GPU.

## Lanes

| Lane | Owns | Delivers |
|---|---|---|
| t5-a-player | new `vr360/` (decode, GPU shader, pose prediction), `tests/test_vr360_view.py` | Local file and user URL player: equirect/180, SBS/TB detected and shown as left eye; view from pose with prediction by angular rate; frame carries its pose number so the goggles log gives pose-to-display latency. CI test = the recon self-test with negative control. Stage "think": late crop on the goggles (render wider, crop by fresh pose) only if the HAL call is found read-only; receiver rebuild for goggles-side idle dim in the same stage. |
| t5-b-web360 | new `ui/360.*`, local page for the YouTube IFrame API | YouTube 360 through `setSphericalProperties` at 100 Hz from pose, checked by `getSphericalProperties`; served from localhost with the required Referer policy (unverified). No downloading, no hiding of player UI or ads. |
| t5-c-partner | site repo `api/server.py` `/go/` list, `ui/360.*` link row, outreach draft | Slugs `deovr` and `deovr-app` with UTM, counted without cookies; "Partner link" label; MVP demo (own 360 video in the goggles with head turns, PC recording + GoPro at the eyepiece); letter to DeoVR (draft in the 360 recon note) sent after the MVP under the outreach rules. |

Owner action, folded into the single camera-stand session of T2: play any SBS clip in the DJI player
from the SD card and turn the head while an agent reads display registers (read-only).

Unverified going in: SBS switch on Goggles 3, crop call in the display HAL, DeoVR terms and whether their
analytics read UTM, IFrame API on localhost, real pose-to-display latency.
