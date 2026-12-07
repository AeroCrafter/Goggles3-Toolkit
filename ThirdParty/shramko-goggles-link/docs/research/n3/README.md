# DJI Goggles N3 knowledge pack

Research snapshot: **2026-12-01**, primarily for owner-reported firmware
**`01.00.06.00`**. **PC-to-N3 video is not working or demonstrated by this pack.**
The target milestone is Windows application video over USB, with head tracking
deferred. The intended sender is a Windows desktop with an RTX 3060 12GB;
the recorded investigation used Ubuntu 24 and an RTX 4060.

This directory collects research from Zethrus's
[published research snapshot](https://github.com/Zethrus/shramko-goggles-link/tree/28df4753e1e0a771385e2c4a7077c837ecce08ed)
for the N3 lane in the [contributor discussion](https://github.com/AndriiShramko/shramko-goggles-link/discussions/10).
It contains documentation, evidence metadata and redacted observations only.
It adds no probe scripts, launcher changes, model guards, receiver, installer,
firmware or test runner to the product.

## What is established

- **USB identification works on the recorded 0600 device.** Cached descriptors
  show RNDIS, storage and vendor bulk interfaces. One bounded, previously
  approved heartbeat/identity exchange returned `E3T ZV300` and a build string.
  That is not a firmware-version query or proof of video support.
- **USB address resolution worked once.** A peer on the USB link answered ARP
  for `192.168.60.2`. No IP video service or player-control endpoint was verified.
- **The archived firmware has a native network-source player.** The stock UI
  reaches it through local queues and Binder. The examined PC-facing routes
  have not supplied a usable source-selection/start/stop operation.
- **Simple reuse of the simulator path has concrete obstacles.** The inspected
  0600 configuration disables it and the corresponding media library is a stub.
  Selected 0900/1000 comparisons did not establish a replacement stock input.
- **The temporary-access route remains unresolved.** The identified secure-debug
  verifier and boot container remain encrypted. Six published TBIE candidates
  failed plaintext validation on each file. Authorization, lifetime and complete
  restoration have not been established.
- **A player helper would need explicit ownership and recovery handling.**
  Selected normal-policy rules permit player IPC from `shell`, but do not
  provide process access. The singleton player can share a backend with the
  stock UI; an independent client with reliable cleanup has not been proved.

These findings do not establish that root is necessary or that every stock
PC-video route is impossible. A successful identity reply, writable transport,
URI string, callback, or local player API is not an end-to-end input path.

## Read first

1. [USB observations and research chronology](GOGGLES_N3.md), including the
   [redacted descriptor record](evidence/n3_usb_cache.json) and
   [matched identity exchange](evidence/n3_identity_exchange.json).
2. [0600 firmware applicability and simulator findings](N3_FIRMWARE_0600.md),
   then the [UI-to-player trace](N3_UI_IPC.md).
3. [Latest decoding and player-client findings](N3_0600_DECODING_PLAYER.md),
   together with the [authorization/policy review](N3_0600_AUTHORIZATION_POLICY.md).
4. [Source and evidence conventions](SOURCES.md), especially the distinction
   between public evidence metadata and retained private artifacts.

## Report and evidence index

The reports preserve investigation order and earlier limitations. A later
report may resolve a tooling barrier or narrow an earlier open question; it
does not retroactively turn an earlier hypothesis into a live result.

| Research topic | Report | Evidence |
| --- | --- | --- |
| USB descriptors and identity | [USB observations](GOGGLES_N3.md) | [Descriptors](evidence/n3_usb_cache.json), [exchange](evidence/n3_identity_exchange.json) |
| Initial 0600 firmware and simulator | [Firmware](N3_FIRMWARE_0600.md) | [Index](n3-firmware-0600-evidence.json) |
| Network player, DLNA, 0900/1000 comparison | [Stock follow-up](N3_STOCK_FOLLOWUP.md) | [Index](n3-stock-followup-evidence.json) |
| USB networking and completed ARP observation | [USB network](N3_USB_NETWORK.md) | [Index](n3-usb-network-evidence.json) |
| Stock services and source-control boundary | [Services](N3_STOCK_SERVICES.md) | [Index](n3-stock-services-evidence.json) |
| Local UI/queue/Binder/player chain | [UI/IPC](N3_UI_IPC.md) | [Index](n3-ui-ipc-evidence.json) |
| Conditional hardware-stage prerequisites | [Prerequisite check](N3_STAGE4_GATE.md) | [Index](n3-stage4-gate-evidence.json) |
| Companion-software investigation and command coverage | [Host control](N3_HOST_CONTROL.md), [historical plan](N3_CONTINUATION_PLAN.md) | [Index](n3-host-control-evidence.json), [coverage ledger](n3-command-coverage.csv) |
| Assistant package and N3 profile | [Assistant](N3_ASSISTANT_CONTROL.md) | [Index](n3-assistant-control-evidence.json) |
| Shared Assistant controller and dispatch | [Controller](N3_SHARED_CONTROLLER.md) | [Index](n3-shared-controller-evidence.json) |
| Assistant table templates and model conditions | [Tables](N3_TABLE_DEFINITIONS.md) | [Index](n3-table-definitions-evidence.json) |
| Fly recovery and media-control candidates | [Fly](N3_FLY_RECOVERY.md) | [Index](n3-fly-recovery-evidence.json) |
| Native source-selection handlers | [Native selection](N3_NATIVE_SOURCE_SELECTION.md) | [Index](n3-native-source-selection-evidence.json) |
| MasterScreenSource / ManageSDRSource | [Source management](N3_SOURCE_MANAGEMENT.md) | [Index](n3-source-management-evidence.json) |
| Root risks and firmware-specific access prerequisites | [Risk assessment](N3_ROOT_RISKS.md), [0600 access review](N3_0600_TEMPORARY_ACCESS.md) | [Access index](n3-0600-access-evidence.json) |
| Secure-debug implementation and side effects | [Secure debug](N3_0600_SECURE_DEBUG.md) | [Index](n3-0600-secure-debug-evidence.json) |
| Authorization decoding feasibility and SELinux policies | [Authorization/policy](N3_0600_AUTHORIZATION_POLICY.md) | [Index](n3-0600-authorization-policy-evidence.json) |
| Firmware version matrix 0112–1300 | [Version matrix](N3_VERSION_MATRIX.md) | Contributor measurements (community, not reproduced here) |
| Published decoding candidates and player-client contract | [Decoding/player](N3_0600_DECODING_PLAYER.md) | [Index](n3-0600-decoding-player-evidence.json) |

## Read-only boundary

No unknown commands should be sent to the goggles. This pack is not a procedure
for service mode, rooting, changing USB roles, loading a receiver, updating
firmware, scanning commands/ports, or transmitting video. Historical approvals
and test bounds apply only to the recorded sessions; they do not authorize
repetition on another device or firmware. No new hardware session was used to
prepare this PR.

The maintainer's [0500/1100 discussion](https://github.com/AndriiShramko/shramko-goggles-link/issues/7#issuecomment-7312129863)
advises against running 1.2.0 on N3 and describes a planned 1.3 model-safety
release. That is a dated statement, not verification that 1.3 has shipped or
that it adds N3 video support. The research fork's guards and test counts are
not imported by this documentation PR.

The [0500 report](https://github.com/AndriiShramko/shramko-goggles-link/issues/7)
and [1100 report](https://github.com/AndriiShramko/shramko-goggles-link/issues/7#issuecomment-7311770022)
are separate testers' observations, not tests of the 0600 archive or proof of
cross-firmware compatibility. Their raw logs are not republished here.

## What would advance the work

Useful new evidence would identify a specific stock PC-facing operation that
reaches the player with an understood inverse, or a firmware-matched access
mechanism with known authorization, side effects and removal. Readable matched
authorization/boot components would help answer the latter questions. A local
client would also need resolved callback lifetimes, shared-player ownership,
bounded shutdown and display restoration before a video experiment.

Existing reports can be compared without running new diagnostics. Contributions
should distinguish the device model and owner-read firmware from USB revision
and build strings, identify exact artifact hashes and function locations, and
state what was actually observed. Redact serials, MAC addresses, host/account
names, personal paths and credentials. Do not present a source-code inference
or another model's result as tested N3 behavior.
