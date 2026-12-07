# Sources and evidence conventions

## Publication provenance

This pack imports the N3 research documents and selected redacted observations
from [Zethrus/shramko-goggles-link at `28df4753e1e0a771385e2c4a7077c837ecce08ed`](https://github.com/Zethrus/shramko-goggles-link/tree/28df4753e1e0a771385e2c4a7077c837ecce08ed).
The docs-only branch starts from upstream commit
[`1850ab840b7074b141deb0e5f80a27c1a2ffbfa7`](https://github.com/AndriiShramko/shramko-goggles-link/commit/1850ab840b7074b141deb0e5f80a27c1a2ffbfa7).
The original research branch and its history are not merged into this PR.

[IMPORT_MANIFEST.json](IMPORT_MANIFEST.json) maps each imported source file to
its published path, with SHA-256 values for both versions. The new overview
and this source guide are editorial additions rather than original evidence.

Changes for this publication are limited to:

- Relocating the reports/indexes into `docs/n3/` and the two redacted JSON
  observations into `docs/n3/evidence/`.
- Adding historical-scope notices and a reading guide so previous approvals,
  pending steps, guards and test counts are not mistaken for current product
  support or authorization.
- Removing runnable probe invocations and the detailed repeat-probe procedure
  from the USB reports while preserving measured outcomes and their limits.
- Updating document references; replacing links to unavailable private files
  with explicit artifact citations; pinning references to fork-only code.

No new reverse engineering or device experiment was performed for this
packaging PR. Study dates and validation claims in the imported files refer
to the original work, not a rerun during publication.

## How to read the evidence

**Live observation** means a result recorded from the owner's device or an
explicitly attributed external tester. The owner reported firmware
`01.00.06.00`; the build reply and USB revision are different fields and do not
independently verify that firmware number. Historical USB identity and ARP
requests were active traffic even though they did not request a firmware or
configuration change.

**Archived implementation evidence** means a retained file, declared
configuration, decompiled function or decoded policy. The 0600 archive matches
the observed build string, but manufacturer authenticity and equivalence to
installed files have not been proved. An allow rule, registered command or
library symbol does not prove effective runtime access or an enabled receiver.

**Inference or unresolved requirement** means a proposed interpretation or a
condition that still needs evidence. Failed candidate decoding, bounded
command coverage, and the absence of a found forwarding path are not proofs
of universal impossibility. The 213-row coverage ledger is one inspected
registry, not a claim that every firmware route was traced.

The main archive used for 0600 research has SHA-256
`2b6091f730f9e002e5dcabb92dea8b2e3a79ad867da6352ded72e3ba94c668ef`.
Detailed reports record individual file hashes, package versions, upstream
commit IDs and source URLs. Keep the 0500/0600/0900/1000/1100 observations
separate; label similarity alone does not establish binary compatibility.

## Public metadata and retained artifacts

The JSON indexes contain hashes, selected observations, source references,
procedure locations and analysis-record identifiers. The CSV records the
coverage and limits of individual registry entries. Neither is a copy of the
complete firmware or all raw analysis output.

Paths beginning with `work/n3/`, and the occasional `.omx/plans/` reference,
name historical files retained in the research workspace. They are not paths
that a fresh checkout can read, not download links, and not files to create
on the goggles. Raw binaries, native-analysis snapshots, captures, external
logs, helper scripts and private plans are deliberately not part of this PR.
Their recorded hashes identify the retained inputs; those hashes alone do
not let a reader reproduce a finding without the corresponding artifacts.

Function addresses use the coordinate system stated in each report. Where
Ghidra's load base is `0x100000`, it must be subtracted to obtain the ELF-relative
address; other targets may use another base. An `ev_...` identifier refers to
a retained analysis record, not a public URL or a device command. Decompiler
types and inferred signatures remain subject to the limits stated in the
reports. Selected central findings were also checked against assembly.

The redacted descriptor fixture contains descriptor string indexes, not the
device's serial string. The identity fixture includes only the matched
heartbeat/identity exchange. Both are static JSON research evidence; no
transport or replay tool is included. Raw unsolicited responses and MAC
addresses remain private.

## Credits and reuse

Research and observations in this pack were assembled on Zethrus's research
branch. External findings are attributed in the individual reports, including
the upstream issue reports and pinned reference projects. Those citations do
not imply their authors tested this pack, approved a device operation, or
verified compatibility with the owner's firmware.

The repository's [license](../../../LICENSE), [third-party notices](../../../THIRD_PARTY.md)
and [NOTICE](../../../NOTICE) remain unchanged. This PR adds no third-party
executable, extracted firmware image, decompiler snapshot or probe implementation.
