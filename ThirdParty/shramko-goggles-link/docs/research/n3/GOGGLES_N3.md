# Goggles N3: stock USB investigation

> Historical research report. See the [knowledge-pack overview](README.md) for
> current conclusions and [source/evidence conventions](SOURCES.md) for scope.
> Past approvals and test results below apply only to the recorded sessions;
> they are not instructions or approval to run commands on another device.

Updated 2026-12-01. **Video input is unproven.** The first milestone is live Windows application
video over USB. Head tracking is deferred. The target is a Windows desktop
with an RTX 3060 12GB; the investigation machine is the owner's Ubuntu laptop (RTX 4060).
The owner's firmware reading is **`01.00.06.00`**. No device command has independently confirmed
or normalized that version. The initial investigation required an unmodified
N3; later approval covers offline assessment of temporary access, with live
device changes still requiring a separately reviewed proposal.

The owner later approved **offline development stages 1–3** of a separate
0600-specific temporary-access approach. The [Stage 1 access review](N3_0600_TEMPORARY_ACCESS.md)
found no candidate with a complete authorization, side-effect and rollback
contract, so conditional client/transport implementation did not begin. This
does not change the rootless findings below or establish that root is necessary.
No new device command was sent; the N3 can remain off.

The subsequent [bounded secure-debug investigation](N3_0600_SECURE_DEBUG.md)
resolved the authorization success callback and found the exact encrypted TEE
component. Successful access would request USB ADB enablement and policy reload;
the daemon's privilege/authentication and TCP branches add further conditions.
The verifier, state lifetime, and complete inverse remain unresolved, so this
pass ends inconclusively without a hardware-test proposal. No root access or
video receiver is established. See the
[evidence and effect ledger](n3-0600-secure-debug-evidence.json).

The [authorization/policy follow-up](N3_0600_AUTHORIZATION_POLICY.md) found no
applicable local decoding path for the encrypted verifier. It decoded the
normal and debug policy candidates and identified broader debug permissions,
without permissive-domain declarations. The actual reload handler and inverse
remain unresolved. Upstream issue #7 adds 0500/1100 reports and a USB Client
mode setup tip, but no qualifying 0600 access or video path. No device operation
followed; current notes use generic host descriptions.

The [decoding and stock-player client study](N3_0600_DECODING_PLAYER.md) then
tested six published TBIE candidates against the exact TA and boot containers;
none passed plaintext validation. Selected normal-policy rules permit player
IPC from `shell`, but no process-launch path is established. The player can
share its backend with the stock UI, and isolated cleanup/restoration remains
unproved. No client implementation or live test followed. The goggles can
remain off; see the [evidence index](n3-0600-decoding-player-evidence.json).

Offline follow-up: the public `01.00.0600` archive pairs that release label with IMaH version
bytes `01.00.06.00` and contains the same E3T build date/time as the live identity reply. Its
simulator parser is present, but simulator mode is disabled and its media implementation library
is a stub. No complete stock input path or justified new device experiment was established.
See [the firmware investigation](N3_FIRMWARE_0600.md) for provenance, function-level evidence,
the media-player lead, and remaining limits. No further USB request was sent in that phase.

A later [passive network check](N3_USB_NETWORK.md) observed a linked USB network interface
with no IP configured on Ubuntu and no traffic. Offline tracing then recovered the stock
`rndis0` address `192.168.60.2` and its setup path. The owner then approved one bounded ARP
check: the first request received a matching reply and the socket closed without further
requests. Host network configuration and cached USB identity matched afterward. This proves
address resolution on the USB link; no IP application service or video receiver is established.

The approved [stock service and player-control investigation](N3_STOCK_SERVICES.md) then
traced FTP, system transports, and media dispatch entirely offline. FTP is a file-transfer
implementation; no stock PC operation was found that selects a network source for the
native player. No new diagnostic or live experiment is justified by that bounded pass.
This does not prove all unmodified routes impossible. The N3 can remain powered off.

The subsequent [focused UI/IPC pass](N3_UI_IPC.md) resolved the stock UI playback
request through local queues, callbacks, and Binder into the native network-source
player. Its protobuf queue envelope includes a process-local pointer. The inspected
external UI commands provide navigation/status/input controls, with no established
operation that supplies a network video source. Stages 4–6 remain conditional;
this offline pass added no live experiment or streaming backend.
The [remaining-stage prerequisite check](N3_STAGE4_GATE.md) also found no
qualifying control operation. It identified an optional liveview-controller
startup gate and additional state-changing handlers; no device test followed.

The approved [continuation plan](N3_CONTINUATION_PLAN.md) has now produced a
[bounded host-control report](N3_HOST_CONTROL.md). Two official packages were
screened, but Fly's protected implementation and Assistant's installer prevented
complete host-command tracing. Three additional firmware candidates provide a
fixed greeting, OTG state handling, and relay state handling; none establishes
PC video input. The [coverage ledger](n3-command-coverage.csv) accounts for all
213 registry rows, including 84 unresolved rows and explicitly limited dispatcher
coverage. No live test qualifies; stages 4–6 remain conditional. The goggles can
stay off, and any later device-dependent work will wait for the owner's explicit
power-on confirmation.

The approved [Assistant follow-up](N3_ASSISTANT_CONTROL.md) subsequently resolved
the installer barrier and recovered the valid application archive contents. It
identified the N3's explicit goggles-page profile, eight maintenance routes in
the goggles plugin, and a simulator command that launches a PC process. None
establishes N3 video input. No device command or streaming implementation followed.

The subsequent [shared-controller trace](N3_SHARED_CONTROLLER.md) resolved the
goggles parameter handler and its base WebSocket dispatcher. The handler registers
13 commands; generic writes carry numbers, and named commands select 16-bit table
IDs. Unknown commands return the registered-command list, with no generic forwarding
fallback. No adapter into the stock player's source setter was established. Actual
N3 table definitions/effects and other service routes remain unresolved. Hardware
testing stays paused; no power-on or device operation was requested.

The approved [table-definition investigation](N3_TABLE_DEFINITIONS.md) recovered
and decoded all four Assistant templates plus its 1,038-entry alias map. The
templates label existing device table items; they do not establish the N3's
runtime command list. The compiled ZV300 profile enables the shared manager,
but the bounded media screen found no operation linking PC video to the player.
This closes the Assistant-table lead without a device test. Keep the goggles
off; resume this lead only with new evidence of a specific stock input operation.
The unmodified route remains unproven, and root is not shown necessary.

The approved [offline DJI Fly investigation](N3_FLY_RECOVERY.md) then recovered
22 protected DEX files, all matching their original checksums. The inspected
goggles Wi-Fi capability map lists screen mirroring for Goggles 3, not N3.
Other screened controls describe latency or source IDs, with no established
PC input transport. Native SDK body tracing was incomplete at that boundary.

The subsequent [targeted native analysis](N3_NATIVE_SOURCE_SELECTION.md) resolved
the tooling barrier and inspected the three selected entry points. The latency
setter sends one byte and has a matching 0600 media-server callback. The inspected
MasterScreen lifecycle has a false start predicate. N3's special receiver value
routes an 11-byte live-view control packet, including a keyframe-request bit;
it does not supply video frames.

The approved [separate source-management trace](N3_SOURCE_MANAGEMENT.md) then
resolved `MasterScreenSource` / `ManageSDRSource` to shared value converters,
with integer or source-ID/action parameters. Java/JNI serialization and generic
capability dispatch were traced, but no N3-specific handler or mapping to a
PC-accessible receiver was established. This bounded lead is closed pending new
concrete evidence; it does not prove a runtime rejection or that all stock
routes are impossible. No device experiment or Windows streaming backend
qualifies. The goggles can remain off, and root is still not proved necessary.

## Scope of this publication

The original research fork also contained passive inventory helpers, bounded
identity/ARP probes, and model guards. Those scripts, tests and product changes
are not part of this knowledge pack. Statements about their behavior or test
counts describe the historical fork only. This PR does not enable N3 support
or change the upstream launcher's model checks.

## Observed on the connected N3

The powered-on goggles were connected directly from laptop USB-A to goggles USB-C. Collection
read cached attributes only. The redacted fixture is [n3_usb_cache.json](evidence/n3_usb_cache.json).
Its binary descriptor data contains string indexes, not the string values or serial number.

| Field | Observed value |
| --- | --- |
| USB product, serial suffix removed | `Goggles_N3` |
| VID:PID | `2ca3:0020` |
| USB descriptor version / device revision | `2.10` / `0504` |
| Enumerated speed | 480 Mbit/s; throughput was not measured |
| Configuration | 1, eight interfaces, alternate setting 0 |
| Interfaces 0–1 | RNDIS, `rndis_host` |
| Interface 2 | Mass storage, `usb-storage` |
| Interfaces 3–7 | Vendor bulk `ff/43/01`, no kernel driver bound |
| Interface 4 | Bulk OUT `0x04`, IN `0x85`, 512-byte packets |
| Descriptor size | 231 bytes |
| Descriptor SHA-256 | `467f73edfc4665762ab3c3633aff7cd25a03483d3ae7d340e4a51098147f9ee0` |

No ADB-class interface appears in this configuration. `0504` is a USB device revision, not
an independently established goggles firmware version. Unbound vendor interfaces are not by
themselves a driver problem. Enumeration establishes that the cable carries data; it does not
establish a video receiver, sustained throughput, or Windows driver compatibility.

## What the stock protocol evidence establishes

The pinned [goggles-bridge protocol](https://github.com/Ammaar-Alam/goggles-bridge/blob/b307f4d08f3c361a5b823094d487328dd7d08738/docs/PROTOCOL.md)
uses this interface layout for stock Goggles 2 video. Its
[control serializer](https://github.com/Ammaar-Alam/goggles-bridge/blob/b307f4d08f3c361a5b823094d487328dd7d08738/goggles_bridge/control.py)
defines the heartbeat and identity requests recorded below. This is transport evidence, not
an N3 compatibility claim. The same project's
[retail Goggles 3 experiment](https://github.com/Ammaar-Alam/goggles-bridge/blob/b307f4d08f3c361a5b823094d487328dd7d08738/docs/research/GOGGLES3.md)
got valid identity replies and successful video transfers without any picture on that firmware.

The upstream [session implementation](https://github.com/Ammaar-Alam/goggles-bridge/blob/b307f4d08f3c361a5b823094d487328dd7d08738/goggles_bridge/session.py)
rejects unfamiliar identities even with simulator activation disabled. Therefore, its ordinary
probe cannot be treated as an authoritative N3 compatibility test. A diagnostic must record an
unknown identity without assigning it Goggles 3 capabilities.

[N3 mobile protocol research](https://github.com/samuelsadok/dji_protocol/blob/50c71b65fdb6825783f724e5cd3c1f09c2aa88ce/usb_mobile_protocol.md)
demonstrates video leaving the goggles. It does not demonstrate the reverse path.
[DJI's FAQ](https://www.dji.com/goggles-n3/faq) does not support flight simulators or HDMI input.
The existing project's Eyepiece receiver requires goggles-side installation; it cannot satisfy
the unmodified-device requirement. No suitable stock N3 video receiver has been established.

## Approved identity experiment — completed once

The owner approved implementation, testing, and execution of the exact exchange below. It ran
once on 2026-11-30 at 18:51:47 UTC from the Ubuntu machine, using system libusb 1.0.27.

- Heartbeat: all 19 request bytes sent; matching successful reply, including valid CRCs.
- Identity: all 14 request bytes sent; matching successful reply, including valid CRCs.
- Identity text: **`E3T ZV300 AC Oct 24 2025|12:45:48`**.
- Three reads returned 144 bytes. One unsolicited frame was ignored; it did not unlock identity.
- Probe elapsed time through the exchange: 27.027 ms, including host preflight and setup.
  Including cleanup and cached-state recheck: 28.458 ms. These are not video latency measurements.
- Interface release succeeded. The redacted device identity, address, configuration, descriptor
  fingerprint, and required alternate setting matched afterward. No driver remained on MI04.
- The owner subsequently confirmed **Normal interface** on the goggles.

The reviewed [protocol fixture](evidence/n3_identity_exchange.json) retains the two
requests and matched replies, with no serial or unsolicited payload. The full local report is
under ignored `work/n3/identity-001.json` and is not published. The identity establishes the
observed model code and a build string; it does not independently establish the firmware version
or a video receiver. The owner's firmware value remains `01.00.06.00`.

### Historical scope and validation

The recorded heartbeat and identity exchange was active USB traffic, not a
passive read. The approved run was limited to two outgoing packets on interface
4, one attempt per request, with a three-second transfer deadline and a bounded
receive budget. It requested neither root nor simulator/video activation.
Interface release and cached state were checked afterward. Exact matched
request/reply bytes remain in the redacted evidence fixture for analysis only.

The original host helper and fake-transfer tests are not shipped here. No
commands, repetition procedure, driver changes or live test are requested by
this documentation. Successful identity replies do not qualify a video or
privileged command on N3.

## Decision gates after identity

1. The successful identity reply establishes the control route and `ZV300` as a concrete research
   target. Subsequent [offline firmware analysis](N3_FIRMWARE_0600.md) found the simulator stream
   parser, a disabled simulator mode, and a stub media implementation. The examined player path
   did not establish a replacement USB input. This is evidence against simply reusing the Goggles 2
   simulator route on the inspected build; it is not a verdict on every undocumented stock route.
   The [approved offline follow-up](N3_STOCK_FOLLOWUP.md) traced the network-player/DLNA lead and
   compared 0900/1000 archives without finding a qualifying stock input. A separate
   [root-risk review](N3_ROOT_RISKS.md) does not authorize rooting or receiver installation.
2. A simulator or video experiment needs specific receiver evidence and a separately reviewed
   procedure. If no candidate is established, stop the port as unproven under the stock-only
   constraint; do not infer hardware impossibility or substitute a rooted solution.
3. If a candidate is established, prove a known picture and moving counter through the lenses.
   Then integrate a separate stock backend with the Windows host's capture/NVENC path. Keep head tracking
   deferred and discover N3 decoder limits independently of Goggles 3's encoder constraints.
4. Validate a real application for five minutes, three cable reconnects, and a power cycle
   returning to the ordinary stock UI. Measure displayed cadence and latency separately from
   sent frames. Windows version/driver inventory and a live Goggles 3 regression remain pending.

## Historical validation on the research fork

The historical tests used the captured descriptors and fake USB/ADB operations. They cover malformed/truncated
descriptors, redaction, ambiguous selection, blocked modification calls, exact identity matching,
and the supported Goggles 3 branch. Before the live run, 47 tests passed, along with the DUML
self-check and AST parsing of all 19 Python files. A further regression test replayed the
reviewed live replies, bringing that fork's suite to 48 tests. The seven existing waiting simulations
passed with a fake clock and USB inventory in the previous phase. Live N3 work comprises
cached descriptor/network reads, the single approved heartbeat/identity experiment, and
the subsequent passive network observation and single approved ARP experiment documented
above. The ARP addition passed 16 new tests, bringing the repository suite to 64 passing tests.
Neither Windows streaming nor live Goggles 3 regression has been run. The pre-existing sender
loopback harness has a stale argument Namespace (missing `encoder`) and remains a separate
repair before streaming work; this phase does not claim a passing FFmpeg end-to-end test.
