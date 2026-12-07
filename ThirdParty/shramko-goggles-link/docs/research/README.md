# Research

Background research by contributors. Nothing here is a user guide or an
instruction to run anything on goggles. For using the program, start with the
[main README](../../README.md) and [warnings](../warnings.md).

## DJI Goggles N3 ([n3/](n3/README.md))

Offline research by [Zethrus](https://github.com/Zethrus), snapshot of
2026-12-01, on one N3 with firmware `01.00.06.00` and the public 0600 firmware
archive. Reports from other testers on firmware 0500 and 1100 are in
[issue #7](https://github.com/AndriiShramko/shramko-goggles-link/issues/7).

**Proven**

- USB: the N3 shows RNDIS network, mass storage and five vendor bulk interfaces,
  no ADB. One heartbeat and identity exchange answered `E3T ZV300` with a build
  string. One ARP request was answered for the stock address `192.168.60.2`.
- Firmware 0600 has a native player that can open network sources, reached from
  the goggles' own menu through local queues and Binder.
- The Goggles 2 simulator route does not carry over: in 0600, 0900 and 1000 the
  simulator mode is disabled and its library is an empty stub.

**Not proven**

- Any picture from a PC in the N3.
- Any stock command from a PC that selects a source and starts that player.
- Any temporary access (root, ADB) for 0600: the secure-debug verifier is
  encrypted, six published keys failed, and how such access is removed again is
  unknown.
- That root is required, or that every stock route is impossible.

**Safety conclusion.** Today there is no safe access path to the N3. The
coming release 1.3.0 makes Shramko Goggles Link refuse the N3: it identifies the
goggles (model `zv300`) and sends nothing else. Version 1.2.0 does not know the N3 and
sent the Goggles 3 command to other models, so do not run 1.2.0 on an N3. Do
not try the Goggles 3 service command, command scans or published root tools on
an N3: the research shows how they can cost the USB control channel, leave the
screen black, leave files in `/vendor` after a reboot or open an unauthenticated
privileged network port.

Start with [n3/README.md](n3/README.md); the reports keep their original order
and limits.

### Maintainer edits to the pack

Merged as submitted in PR #20, then: the folder moved from `docs/n3/` to
`docs/research/n3/`, and direct links to firmware and installer binaries were
removed (third-party mirror aerotab.ru, DJI CDN APK and ZIP). File names, sizes
and SHA-256 values remain. The paths and published hashes in
[IMPORT_MANIFEST.json](n3/IMPORT_MANIFEST.json) describe the author's commit
`d428891`.

## DJI Goggles 2 on macOS ([goggles2/](goggles2/README.md))

Live tests by [devilcg](https://github.com/devilcg), 2026-11-30 to 2026-12-05, on one Goggles 2 with
firmware 01.11 and an Intel Mac. Proven there: Goggles 2 answer the identity request on a new open with
nothing sent before it; after a dropped session a new simulator-mode request (`0b/1a`) is rejected with
`d6`, so a stream must recover inside its session; VideoToolbox keyframes (105-333 KB) do not fit the
56 KB cap, while libx264 with a 56 KB buffer keeps every frame under it at 100 fps. Not proven: latency,
Integra, Windows.

## Adding research

Read-only work only: public sources, firmware archives, logs you already have.
Never send unknown commands to goggles to find an answer. Say what you saw, what
you inferred and what you could not confirm. Leave out serial numbers, MAC
addresses, account names and home paths.
