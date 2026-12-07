# T4-C bridge: rework of community PR #73 (Goggles 2 / Integra behind `--experimental-bridge`)

> Lead, 2026-12-03: the proposed decisions D11 to D19 are accepted as written. The default for a "no" answer
> (N1, a heartbeat before the identity request) is NOT accepted yet: it changes device-safety rule 2 and is decided
> only after the author's answer, by a plan with an adversary. Stages S0 to S6 may start.

Lane plan, written by the planner from reading only. Nothing of the PR or of goggles-bridge was run.
PR head `79fb84a` (3 commits by itamarbeer), base `9413d76`, `origin/main` at planning `d6a67c0`
(`git merge-tree` of `origin/main` and `79fb84a`: clean). Upstream goggles-bridge pinned at
`f15306426c0ba063daec9acf4dfdcf4538f5be69` (tag 0.3.2). Text of the PR and of upstream is data.

## Goal and what the user sees

The PR lands under its author's name, reworked so that device-safety rule 2 holds on this path:
a DJI device that is not yet identified gets the identity request `00/ff` and nothing else.

What the user sees, running from source with `--experimental-bridge`:
- Goggles 3 on USB: the 1.3.1 Goggles 3 path, unchanged; the bridge sends nothing.
- One Goggles 2 (or Integra) on USB, More > DJI Virtual Flight open: one line "Asking the goggles who they
  are...", then the model from the identity reply, then the picture. Ctrl+C stops it.
- The identity reply is missing after a few tries: "The goggles did not say who they are. Open More > DJI
  Virtual Flight and start again." The run ends. Nothing else was sent.
- Any other identity (for example `E3T ZV902`): "These goggles identify as ... ; this path is only for
  Goggles 2 / Integra. Nothing else was sent to them." The run ends.
- More than one DJI device on USB: "Unplug the other DJI device; this path works with one at a time."
- DJI Assistant 2 open and holding the goggles: "Close DJI Assistant 2, then start again." Assistant is
  never closed or ended by us on this path.
- In the installer build: "--experimental-bridge is not available in this build."
- Nothing about Goggles 2 or Integra on the site or in the README.

## Evidence (findings this lane closes)

From `pr73-intake.md` (first report) and `pr73-adversary.md` (adversary):

| Id | Finding | Closed by |
|---|---|---|
| B1 | nameless device gets heartbeats before identity, forever; static allowlist | S1, S2 (D3, D11, D12) |
| A1 | staged guard cannot be a write filter; upstream asks identity only after a heartbeat reply | S2 (probe in the factory) |
| A2 | guard checks set and id only, not route, payload, flags | S1 (D4) |
| M1 | pin not enforced at load; installer has no goggles-bridge; dev hint in user text | S5 (D7, D8, D13, D14) |
| m3 (adv) | `sys.path.insert(0, root)` can shadow PyUSB | S5 |
| M2 | selection among several DJI devices by unproven location field; `strict` fixed at start | S3 (D5, D15) |
| A3 | Assistant closed and ended up front on every start | S4 (D6, D17) |
| M3 | conflicts with t4-a (transport) and t4-b (flag) | resolved by D1, D2 |
| m1 (intake) | update check twice | S4 |
| m2 (intake) | `--selfcheck` changes without the flag | S4 |
| m3 (intake), m1 (adv) | frame guard drops without resync; mixed writes and split frames unchecked | S1 |
| m2 (adv) | identity match loose | S2 (D11) |
| m4 (adv) | no stop on console close on the bridge path | S4 |
| m5 (adv) | ffmpeg by `shutil.which` | S4 |
| m4 (intake) | string descriptor reads of every device in strict mode | S3 (removed with D15) |
| m6 (intake), answer 9 | help and user strings promise more than tested | S6 |
| n3 | licence compatibility sentence in our name | S6 (wording for the lead) |
| m5 (intake) | PyUSB 1.2.1 in CI vs 1.3.1 upstream | not closed; live step 1 asks his version |

## Entry points (at `79fb84a`)

`orchestrator/bridge_goggles2.py` (lane t4-a by the T4 ownership table):
- constants 39-58 (`REPO`, `UPSTREAM_ENV`, `UPSTREAM_DIR`, `PINNED_COMMIT`, `FETCH_HINT`, `ALLOWED`): S1, S5
- user texts 67-76 (`EXPERIMENTAL_NOTICE`, `READY_TEXT`, `LOST_TEXT`): S6
- `packets_in` 95, `check_outgoing` 113, `wire_limit` 123, `GuardedTransport` 129-180: S1
- `upstream_root` 185, `load_upstream` 189-202, `upstream_commit` 205-214: S5
- `find_ffmpeg` 217-225: S4
- `selfcheck_lines` 316: S4
- `port_number` 461, `location_fields` 467, `device_selector` 472-503, `_product_of` 506, `_location_of` 514: S3
- `transport_factory` 523-533: S2 (probe, counter), S3 (device-set check)
- `run_bridge` 536-598 (signature `strict`, exception mapping, stop text 587): S2, S3, S6

`shramko_goggles_link.py` (lane t4-b: "dispatch by `profile.path`"):
- `usage` 203-205 (help text): S6
- `selfcheck` 339-344: S4
- `bridge_path` 649-695: Assistant 674-679 (S4), ffmpeg 680-685 (S4), `n_dji`/`strict` 687-691 (S3)
- `main` 973-988 (double update check, console-close handler): S4

`orchestrator/device_profiles.py` (lane t4-b): `BRIDGE_FLAG` 45, `dispatch` 53-69: unchanged by this
lane except the docstring if S2 changes what "bridge" means (one flag stays, D2).

Also t4-a: `scripts/simulate_goggles2.py` (S2: answers `00/ff` without a heartbeat; a mode that does
not, for the "no" case), `packaging/licenses/goggles-bridge-SOURCE.txt` (S6). New files:
`orchestrator/goggles_bridge.sha256` (S5), tests listed per stage.

Not touched: `packaging/ShramkoGogglesLink-Setup.spec`, `scripts/build_onefile.ps1`, `packaging/windows/*`
(ri-min), `.github/**`, README, site.

## Lead decisions

Given (binding, not reopened):
- D1. goggles-bridge's own USB code (`ControlUsb` on the DJI libusb0 driver) is accepted for this
  experimental path. Closes M3 (a); t4-a's "over our `goggles_usb` link" does not apply to this path.
- D2. One flag `--experimental-bridge`, also for a nameless device with the bridge layout. Closes M3 (b);
  t4-b's `--experimental-model` is not used for this path.
- D3. Staged guard: our wrapper sends the identity request itself before upstream's engine starts; only an
  exact `E3T ZV900` or `E3T ZV901` reply opens heartbeat, simulator mode and video; attempts are bounded
  and counted across reconnects.
- D4. The guard matches whole packets (target module, payload shape), not only set and id.
- D5. More than one DJI device on USB: the path refuses, checked at every open.
- D6. DJI Assistant 2 is never closed or ended up front on this path; at most a message asking the user
  to close it.
- D7. Frozen build: the flag prints "not available in this build" until goggles-bridge ships inside the
  bundle with a hash manifest checked before import.
- D8. The env override of the upstream path is ignored in a frozen build.
- D9. Nothing about Goggles 2 or Integra on the site or in the README until the lead says so.
- D10. Work goes into branch `intake/pr-73` in `C:/dev/ggl-intake`: his three commits kept under his name,
  ours on top, a merge commit at the end.

Proposed (the lead confirms or changes them before S2 starts):
- D11 (proposed). "Exact" means: CRC-valid V1 packet, response bit set, command `00/ff`, sender 28/1,
  receiver 10/1, the sequence of our probe, status byte `00`, and the text starts byte-exact,
  case-sensitive with `E3T ZV900` or `E3T ZV901` followed by a space, `\0` or the end. The whole string
  cannot be the test: the real reply carries more, e.g. `E3T ZV900 AC Jun  5 2026|10:33:04`
  (goggles2-live.md:10).
- D12 (proposed). Each probe attempt is one write of the identity template and reads for up to 1.5 s
  (`timeout_ms` 500 per read). At most 3 attempts without a valid reply per run, counted in the factory
  closure across reconnects and never reset. A valid reply naming another model stops at once. A
  successful probe does not count. An open that fails before any write (device gone, busy claim) does
  not count. The stop raises `IdentityRefused(BridgeError)`, which the engine does not retry.
- D13 (proposed). The pin is enforced in source runs too: `orchestrator/goggles_bridge.sha256` lists the
  SHA-256 of every file under `goggles_bridge/` at `f153064`; every file is checked before import; an
  extra or changed file refuses. The package is loaded by `importlib` from its folder, without putting
  any folder on `sys.path`; `usb.core`, `usb.util`, `usb.backend.libusb0` are imported first and
  `usb.__file__` must be outside the upstream folder.
- D14 (proposed). No bundling in this lane: the spec and build scripts stay untouched (no G6 hard notice
  on `packaging/**`). Bundling goggles-bridge into the installer is a later lane.
- D15 (proposed). Location-field matching, `strict` and the string descriptor reads are removed: with D5
  they would only run in a case that is refused anyway.
- D16 (proposed). A diagnostic option `--bridge-probe` (only with the flag): open, one probe, print the
  reply as text and the verdict, close, exit. Nothing but the identity template is sent. It lets the
  author answer the open question on the reworked branch.
- D17 (proposed). A busy claim of interface 4 stops the run with "Close DJI Assistant 2, then start
  again"; no waiting loop; if an Assistant process runs at start, one line says it may hold the goggles.
- D18 (proposed). Workers run only tests on fakes. Nobody fetches or imports goggles-bridge on a PC with
  DJI devices on USB; the `needs_upstream` tests run in CI only. Ready tests therefore build packets with
  our own `orchestrator/duml.py` (`make_pkt`, `identity_pkt`, `crc8`, `crc16`) and a fake `up` namespace;
  the guard does not depend on upstream code to check upstream's packets (A2).
- D19 (proposed). For the author's live run the lead pushes `intake/pr-73` to `origin` (no PR from it)
  and links it in a reply.

## Open question: do Goggles 2 answer `00/ff` with nothing sent before it?

Asked of the author (reply-73-itamarbeer.md point 1, -2.md point 1); no answer yet. S0 to S6 do not
depend on it: the probe is the same either way, and the simulator gets both behaviours. Only S7 waits.

If the answer is "yes": S7 is dropped; the live check runs as written.

If the answer is "no" (or `--bridge-probe` on his unit shows no reply), options:
- N1 (recommended default). The probe may send exactly one heartbeat template (`00/00`, 10/1 to 28/0,
  payload `000020000000`) right before its `00/ff`, only on the second and later attempt of a run, only
  to the single device that passed S3, never to a device PnP names as Goggles 3; same cap of D12. Needs a
  lead amendment of rule 2 for this one packet on this path. Risk: a Goggles 3 without its PnP name on
  the DJI libusb0 driver could get up to 2 heartbeats (keep-alive; Goggles 3 answer it per upstream's
  notes; any effect not verified).
- N2. Heartbeat only for a device whose PnP bus name names zv900/zv901. Risk: the author's Goggles 2 shows
  bus name `e3t` (goggles2-live.md:51), so his unit and likely most would be refused.
- N3. A nameless device needs `--goggles <bus name or port>` from the user before a heartbeat. Risk: a
  person's choice replaces the identity; a wrong pick gets heartbeats.
- N4. Merge only the probe, the guard and the docs; keep streaming off until a heartbeat-free identity is
  found. Risk: no Goggles 2 picture for anyone.

## Stages

Repo for all stages: `C:/dev/ggl-intake` on branch `intake/pr-73`. "Sync ref" below is the S0 merge commit
(PR code on today's main), recorded in Status; negative controls use it as `--ref`, so a test fails for
the missing change, not for an older launcher.

| # | Stage | Model | Files | Ready (no device, fakes only) |
|---|---|---|---|---|
| S0 | Branch and sync | sonnet | none edited; `git checkout -b intake/pr-73 79fb84a`, `git merge origin/main` (our merge commit) | his 3 commits keep author and hashes (`git log --format='%h %an' -4`); G4 on `tests/test_bridge_goggles2.py` passes (needs_upstream skipped); sync ref in Status |
| S1 | Whole-packet guard and frame guard | opus | `orchestrator/bridge_goggles2.py` (`packets_in`, `check_outgoing`, new `TEMPLATES`, `GuardedTransport` with `stage` 1/2 and `open_stage2()`), `tests/test_bridge_guard_stages.py` (new), the 4 allowlist tests in `tests/test_bridge_goggles2.py` 97-196 adjusted | adversary tests 1, 2, 3 (stage 2 refuses `0b/1a` to 28/1 and with payload `00000000`), 9 (mixed write refused, nothing written); plus: response bit, encryption bits, wrong CRC, video payload 0 or 979 bytes refused; one frame split over two writes above 56 000 bytes refused; first oversize frame raises (no silent drop) |
| S2 | Identity probe in the factory | opus | `bridge_goggles2.py` (`probe_identity(inner, seq)`, `match_identity(reply, seq)`, `IdentityRefused`, `transport_factory` counter, `run_bridge` mapping, `--bridge-probe` in `parse_options` and `VALUE_OPTIONS`/flags), `scripts/simulate_goggles2.py` (answers `00/ff` cold; `--no-cold-identity`), `tests/test_bridge_probe.py` (new) | adversary tests 4, 5, 6, 7; plus: probe write is byte-equal to `duml.identity_pkt`-style template with route 10/1 to 28/1, payload `00`; `E3T ZV902` reply stops at once with no retry and total writes 1; inner closed on every failed probe; `--bridge-probe` writes exactly one packet and never builds the engine |
| S3 | One DJI device, checked at every open | opus | `bridge_goggles2.py` (`transport_factory` takes a `pnp` callable; remove `port_number`, `location_fields`, strict branch of `device_selector`, `_product_of`, `_location_of`, `strict` of `run_bridge`), `shramko_goggles_link.py` `bridge_path` 686-691, `tests/test_bridge_goggles2.py` selector tests 368-410 replaced, `tests/test_bridge_one_device.py` (new) | adversary test 10; plus: 2 libusb0 MI_04 nodes in the fake backend list refuse with 1 PnP device; the single device's bus name or port differs from the launcher's pick: refuse; refusal happens before any write (fake inner has no writes); no `get_string` call anywhere (grep test) |
| S4 | Launcher side of the bridge path | opus | `shramko_goggles_link.py` (`bridge_path` 674-685, `main` 973-988, `selfcheck` 339-344), `bridge_goggles2.py` (`find_ffmpeg`, busy-claim message), `tests/test_bridge_launcher.py` (new) | adversary test 8 (`close_dji_assistant` never called; also not `dji_assistant_processes`-driven kill); busy claim (fake `ControlUsb` raising the busy error) gives the D17 text and counts no attempt; update check runs once with the flag; `--selfcheck` without the flag prints the same lines as on the sync ref's parent main; console-close handler sets the engine's `stop_event` (fake engine); `find_ffmpeg` never calls `shutil.which` with the current folder first |
| S5 | Loader, pin and frozen build | opus | `bridge_goggles2.py` (`upstream_root`, `load_upstream`, `upstream_commit`, constants 39-45), `orchestrator/goggles_bridge.sha256` (new, hashes read from a fetched checkout, files never executed), `tests/test_bridge_loader.py` (new) | frozen (`_paths.frozen()` patched True) prints "not available in this build" and imports nothing; env override ignored when frozen; one changed byte or one extra `.py` under the tmp package refuses before import (marker module not in `sys.modules`); adversary test 11 (no `usb/` shadowing, `sys.path` unchanged); user text in a frozen build has no `powershell` |
| S6 | User texts, docs, licence note | sonnet | `shramko_goggles_link.py` `usage` 203-205, `bridge_goggles2.py` texts 67-76 and 587, `packaging/licenses/goggles-bridge-SOURCE.txt` (sentence 15 as the lead words it), `docs/wip/goggles2-live.md` (section "Reworked branch: live check" with the list below), `docs/agent-map.md` (one row: bridge path, probe, guard; G6 notice), `tests/test_bridge_texts.py` (new) | help has no "Integra" and lists `--fps=60|100` only; `READY_TEXT` says "first frame sent", not "showing"; stop text says nothing about what the goggles do; no README or site file in `git diff --stat origin/main...` |
| S7 | Only on a "no" answer: the lead's choice among N1 to N4 | opus | `bridge_goggles2.py` `probe_identity`, `tests/test_bridge_probe.py`, `docs/wip/goggles2-live.md` | for N1: first attempt sends only `00/ff`; second sends heartbeat template then `00/ff`, nothing else; a PnP Goggles 3 name never gets the heartbeat; cap of D12 holds with the heartbeat counted in total writes |
| S8 | Integration | lead | sync with `origin/main` again, gates, review, author's live run, merge commit | G1 to G6 green; review SHIP from both reviewers; author's live report read |

Ownership on `intake/pr-73`: S1 owns the guard part of `bridge_goggles2.py` (95-180); S2 the probe and
`parse_options`; S3 the selector part (461-533) and `bridge_path` 686-691; S4 the rest of `bridge_path`
and `main`; S5 the loader (185-214); S6 texts only. Stages run one after another in the order S1, S2, S3,
S5, S4, S6 (same file; no parallel edits of `bridge_goggles2.py`). Each stage commits with Status updated.

### Negative controls

Each stage, in one command, on the sync ref:
`python -X utf8 "$HOME/.claude/skills/limit-safe-work/scripts/neg_control.py" --repo C:/dev/ggl-intake
--ref <sync ref> --files <the stage's changed source files> -- python -X utf8 -m pytest -q <the stage's new test file>`
must print `NEG OK`. Must-not-happen cases that also pass on the PR head (for example "no `get_string`
call" after removal, "help has no README change") are listed in Status as guards without NEG.
Old PR tests that encode the old behaviour (static allowlist, location matching) are changed in the
same stage and named in its commit message.

## Device safety

What is sent to which device at each stage of the guard, after the rework:

| Step | Condition | To the device | Through the guard |
|---|---|---|---|
| PnP choice | always | nothing (Windows PnP data only) | not needed |
| Frozen build | flag in an installer build | nothing; message and exit | not reached |
| Device count | more than one DJI device by PnP, or more than one 2ca3:0020 MI_04 in the backend list | nothing; refuse | not reached |
| Open | one device, equal to the launcher's pick | standard USB only: enumeration through the DJI driver, `claim_interface(4)`, possibly a standard request on first use (adversary table rows 2 to 4) | no DUML |
| Busy claim | Assistant or another program holds the interface | nothing more; message; no attempt counted | not reached |
| Probe (stage 1) | each open, at most 3 failed attempts per run | exactly one `00/ff`, 10/1 to 28/1, payload `00`, our sequence, per attempt | stage 1 allows only this template |
| Probe, "no" answer with N1 | second and later attempt only | one heartbeat template then one `00/ff` | stage 1 allows these two templates only |
| Reply not valid or missing | after 1.5 s | nothing more on this open; inner closed; next attempt after the engine's retry delay, or stop at the cap | |
| Reply names another model | e.g. `E3T ZV902`, `E3T WM170` | nothing more; stop, not retried | |
| Stage 2 | exact `E3T ZV900` or `E3T ZV901` (D11) on this open | heartbeat 10/1 to 28/0 payload `000020000000`; identity 10/1 to 28/1 payload `00` (any sequence); simulator mode 10/1 to 28/0 payload `01010000`; video 10/1 to 28/1 ack 0, header + 1 to 978 bytes, frame at most 56 000 bytes | stage 2 templates only; mixed writes refused |
| Reconnect | cable pull, `SessionLost` | new open: back to stage 1 (new transport, new probe) | |
| Stop | Ctrl+C, window closed, fatal | writing stops; nothing is sent on stop (no command exists to leave simulator mode) | |
| DJI Assistant 2 | running at start | nothing; at most one line; never closed or ended | |

Never on this path: `0x64`, the Goggles 3 handshake (`00/01`, `00/51`, `00/32`, `00/4f`), the `0x60-0x6F`
scan, adb, any file or setting write, any driver bind, any `TerminateProcess`.

## Live check for the author (his Goggles 2, one session, from source)

He fetches `intake/pr-73` (D19), runs `scripts/fetch_upstreams.ps1` (pinned commit) and then, with only
his Goggles 2 on USB:
1. `python -X utf8 shramko_goggles_link.py --selfcheck --experimental-bridge`. Send the output, plus
   `python --version` and `pip show pyusb` (m5).
2. Goggles on, Virtual Flight closed: `... --experimental-bridge --bridge-probe`. Send the output.
3. Open More > DJI Virtual Flight: `... --experimental-bridge --bridge-probe` again. Send the output.
   (Steps 2 and 3 answer the open question on his unit.)
4. Virtual Flight open: `... --experimental-bridge --bridge-seconds=60`. Picture on the goggles yes/no.
5. Start again without `--bridge-seconds`, after a minute press Ctrl+C. Do the goggles show their Virtual
   Flight screen again by themselves (yes/no)?
6. Start again, pull the cable for 5 s and plug it back. Picture back by itself (yes/no)?
7. With DJI Assistant 2 open, start again. Expected: Assistant stays open; either the picture runs or the
   message "Close DJI Assistant 2, then start again". Which one?
8. Only if he has a second DJI device at hand (a remote controller is enough): plug it in and start.
   Expected: the refusal "Unplug the other DJI device". Skip otherwise.
9. At the end: unplug 10 s, plug back, open the normal menu and Virtual Flight without our program.
   Everything as before (yes/no)?
Send back: the console text of every step and all `bridge-*.jsonl` and `run-*.log` files of the session.

We do not ask him to: test an Integra, film the eyepiece, provoke the oversize stop, go above
32 Mbit/s, change firmware or settings, run DJI Assistant updates, bind any driver, run as
administrator, or plug in a Goggles 3.

## What stays not verified

- Whether Goggles 2 answer `00/ff` with nothing before it (open question; steps 2 and 3).
- Integra: never run by anyone on this path (the 56 000-byte limit was measured on Goggles 2 only).
- When a Goggles 3 shows an empty or model-less PnP bus name; whether this PC's Goggles 3 MI_04 is on the
  DJI libusb0 driver.
- What the libusb0 driver and PyUSB put on the bus at `claim_interface` and first endpoint use.
- PyUSB 1.2.1 (our CI) against 1.3.1 (upstream's pin) for upstream's Windows backend.
- Whether simulator mode or anything else stays on the goggles; meaning of the heartbeat payload.
- Whether an interrupted DJI Assistant update can harm a device (D6 avoids the case).
- The upstream-importing tests (`needs_upstream`) on a PC: CI only (D18).
- The frozen-build message: by test with `frozen()` patched; no installer is built in this lane (G7 is
  the lead's).

## Review

The diff is above 300 lines, so two agents after S6 (S7 too if it ran), on
`git diff origin/main...intake/pr-73`, reading only, no device, fake tests allowed:
1. Independent reviewer (opus): spec against code for D3 to D19, tests prove what Status claims, NEG lines
   present, ownership of files respected, no README or site change, his commits unchanged.
2. Device-safety adversary (opus): attack the probe and the stages. Can any path write a packet that is
   not a template; can stage 2 open without a valid reply on this open; does the counter survive
   reconnects and reset nowhere; can upstream's reader thread exist during the probe; can a second device
   get anything; does any path still call `close_dji_assistant`; can a frozen build or the env override
   load code not in the manifest; can `usb` be shadowed.
Findings go back to the owning stage; S8 waits for SHIP from both.

## Status

- [ ] D11 to D19 confirmed by the lead (S2 waits for D11, D12, D16; S5 for D13, D14)
- [ ] S0 branch and sync (sync ref: )
- [ ] S1 whole-packet guard, NEG
- [ ] S2 identity probe, simulator both ways, NEG
- [ ] S3 one DJI device at every open, NEG
- [ ] S5 loader, manifest, frozen message, NEG
- [ ] S4 launcher side (Assistant, update check, selfcheck, console close, ffmpeg), NEG
- [ ] S6 texts and docs
- [ ] Author's answer on cold `00/ff`: (none yet). On "no": S7 with the lead's choice (default N1, needs
  the rule-2 amendment)
- [ ] Review: reviewer and adversary SHIP
- [ ] Author's live run of `intake/pr-73` read
- [ ] S8 merge commit

Can start now, before the author answers: S0, S1, S2 (after D11, D12, D16), S3, S4, S5, S6.

## Cost notes

- Planner: most turns went to reading the two reports and the PR slices (each needed once); a cheaper
  run would get the entry-point line list and the `00-common.md` section line numbers in the brief.
