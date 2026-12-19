# DJI Goggles 3 firmware: public versions and reported compatibility

Research note for [issue #28](https://github.com/AndriiShramko/shramko-goggles-link/issues/28).
Snapshot: upstream `main` @ `52c0b482` (2026-12-18), program version 1.8.0; sources for the first
two pushes retrieved 2026-12-19. This third revision (2026-12-20) adds, with an **updated evidence
cutoff of 2026-12-20**: [goldfinv's independent cross-check](https://github.com/AndriiShramko/shramko-goggles-link/issues/28#issuecomment-7874748002)
of the register against public sources (posted 2026-12-19 on #28 after the review invite here) and the additional reports
it points at, each re-verified here against its original thread; the same-day DJI aircraft-bundle
notes bearing on the 2026-04-23 Table 1 entry; and the maintainer's 1.8.1 live check (2026-12-19,
published upstream after this note's snapshot commit, so its file is cited by pinned blob).
This revision incorporates previously overlooked reports identified by goldfinv,
alongside newer evidence published after the original retrieval date.
Individual report dates are retained below. Research
notes are background, not a support promise: the current support statement
lives in the [README](../../README.md) and [STATUS](../STATUS.md).

Scope: **DJI Goggles 3 (`zv902`) only.** Not the Goggles N3 — its firmware numbers use the same
style and live in their own page: [Goggles N3 firmware](../n3-firmware.md). Read-only research:
public sources, no commands were run on anyone's goggles, no firmware files.

## Summary (what is reported to work)

Derived from the rows in section 2, dated to this snapshot; every line points at its rows.

- **01.00.1400** — works (upstream live) on the maintainer's unit on the 1.2.0-era deploy and on
  1.3.0, 1.5.0→1.5.1, 1.6.0 and 1.6.7 (live checks with a date in the record, except 1.6.7, which
  names 1400 but carries no run date). The 1.6.9 (2026-12-11) and 1.7.0 (2026-12-12) live checks name the unit
  but **not its firmware**, so they are not 1400 confirmations. Community-reported on a second
  unit after an Assistant-2 downgrade to 1400 (#79, bootavo). Community (reported): worked on a
  Windows unit before its update to 1600 (#87, uLightMe), and ~100 fps from source on a macOS
  15.7.3 M1 Max (#113, Zeyphers); one unit reported the same first-copy `/data/local/tmp` refusal
  **on 1400** (#122, fley8; maintainer: "the first report on 01.00.1400") — the refusal is not
  limited to 1300/1600 units. The only build tabled in `KNOWN_BUILDS` in the code.
- **01.00.1300** — works (reported) on 1.2.0 (Windows, AMD, #5; credited in the
  [1.3.0 notes](../releases/1.3.0.md)); on macOS, JF-Belanger's **native build in PR #12
  worked (reported)**: "a couple of hours", stable (2026-12-01; maintainer in the same PR:
  "two hours live in Uncrashed and Liftoff … the longest Mac session anyone has reported so
  far"); on the released 1.6.4 the same reporter's M4 Mac showed the test pattern but not the
  screen — partial, not a total stop (#12, JF-Belanger). #79 first reported a 1.3.x refusal as
  1300; the maintainer
  later matched that unit to 1600 (inferred); the reporter then said the refusal is the same on 1300
  and 1600, and on 2026-12-04 the maintainer concluded that the firmware version is not what decides
  it for that unit — the cause is unresolved. The initial report and the later
  comparison stay separately visible below.
- **01.00.1600** — mixed / unit-dependent on older program versions (1.2.0–1.4.0-era refusals
  #71/#79/#85/#87/#128/#131/#136 and intermittent picture loss (#9), alongside a separate macOS video-delivery
  failure (#124, program version not stated), next to successes
  #8/#52/#72); works (reported) on released Windows 1.5.1 and 1.6.0 on the #85 and #71 units
  (2026-12-05, #76/#71 — community confirmations that came before the maintainer's own 1.7.1
  live check); works (upstream live) on 1.7.1 (2026-12-14),
  1.7.2 (2026-12-14/15), 1.8.0 (2026-12-18) and 1.8.1 (2026-12-19). tinkerglass is validated on
  1600 only ([TINKERGLASS](../TINKERGLASS.md)).
- **01.00.1500** — published 2026-09-01; two macOS branch-build successes on released-adjacent
  code: PR #64 (mj-hwp, M4 Max; recorded in the repo's own stability plan) and PR #13 (kot-ezhva,
  MacBook Air M4, macOS 27.2, 2026-12-01); still no report on a released Windows version →
  mostly unknown. #131's title says that unit worked on 1500 before its update, but names no
  program version → a footnote, not a row.
- **01.00.0100 – 01.00.1000** — published; no compatibility reports found → compatibility unknown.
- On #6's unit (build never named) the program stopped at the SELinux step when the safety check
  found no unique address match — a conditional refusal, not a guarantee that every unlisted build
  stops. Adding a build to `KNOWN_BUILDS` is the separate, safety-reviewed lane of
  [#38](https://github.com/AndriiShramko/shramko-goggles-link/issues/38) and #6 — not this note.

## 1. Published firmware versions (DJI release notes)

Source: the official DJI Goggles 3 release-notes PDF, edition 2026-10-20
([CDN link](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf),
SHA-256 `4726b2caef2de8427f401ac358824b9ec7e840d46be8a285a230efce59487e26`, re-downloaded and
verified 2026-12-19 and again 2026-12-20 — the same file), one page per release; EV-D. The table
reproduces **15 dated entries (14 distinct version
numbers)** — v01.00.1400 appears twice, with two dates. The DJI
[download centre](https://www.dji.com/downloads/products/goggles-3) lists this edition as current.
Independently of this PDF, [goldfinv's cross-check](https://github.com/AndriiShramko/shramko-goggles-link/issues/28#issuecomment-7874748002)
matched 14 of the 15 entries against DJI's own reposted notes and same-day aircraft-bundle notes
on [greyarro](https://community.greyarro.ws/t/dji-goggles-3-firmware-updates/76911),
the [O4 Air Unit](https://greyarro.ws/t/dji-o4-air-unit-firmware-updates/89522) and
[Avata 360](https://community.greyarro.ws/t/dji-avata-360-firmware-updates/108213) threads, an
[intofpv](https://intofpv.com/archive/index.php/thread-29330.html) release thread and press
roundups; those sources were re-read for this revision and agree with the table, except for one
entry, annotated under the table.

| Version | Released (DJI / ISO) | What changed (DJI release notes) | DJI Fly | Source |
|---|---|---|---|---|
| 01.00.1600 | 2026.10.20 / 2026-10-20 | Fixed some known issues | 1.21.16 | [RN PDF p.1](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1500 | 2026.09.01 / 2026-09-01 | Fixed some known issues | 1.21.10 | [RN PDF p.2](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1400 | 2026.06.23 / 2026-06-23 | Fixed some known issues | 1.21.4 | [RN PDF p.3](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1400 | 2026.04.23 / 2026-04-23 † | Fixed some known issues (same version number, earlier date) | 1.21.0 | [RN PDF p.4](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) — see conflict note below |
| 01.00.1300 | 2026.03.26 / 2026-03-26 | Added support for DJI Avata 360; fixed some known issues | 1.20.0 | [RN PDF p.5](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1000 | 2025.10.30 / 2025-10-30 | Added support for DJI Neo 2; fixed some known issues | 1.19.0 | [RN PDF p.6](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0900 | 2025.07.29 / 2025-07-29 | Added settings to lock the screen; fixed some known issues | 1.17.4 | [RN PDF p.7](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0800 | 2025.03.06 / 2025-03-06 | INAV on-screen display with DJI O4 Air Unit / O4 Air Unit Pro; fixed some known issues | 1.16.0 | [RN PDF p.8](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0700 | 2025.01.09 / 2025-01-09 | Added support for DJI O4 Air Unit / O4 Air Unit Pro; fixed some known issues | 1.15.8 | [RN PDF p.9](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0600 | 2024.11.06 / 2024-11-06 | Power Loop in Easy ACRO (Avata 2 + RC Motion 3); Landing Protection (Avata 2); Liveview Stabilization (Neo); fixed some known issues | 1.15.4 | [RN PDF p.10](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0500 | 2024.10.18 / 2024-10-18 | Fixed some known issues when used with DJI O3 Air Unit | 1.15.0 | [RN PDF p.11](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0400 | 2024.09.05 / 2024-09-05 | Added support for DJI Neo; fixed some known issues | 1.14.0 | [RN PDF p.12](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0300 | 2024.07.25 / 2024-07-25 | Added support for DJI O3 Air Unit; fixed some known issues | iOS 1.13.8 / Android 1.13.10 | [RN PDF p.13](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0200 | 2024.05.28 / 2024-05-28 | Wireless streaming; display colour restoration in D-logM/HLG; 4K/100 fps with Avata 2; fixed some known issues | 1.13.4 | [RN PDF p.14](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.0100 | 2024.04.11 / 2024-04-11 | Air 3 / Mini 4 Pro / RC 2 / RC-N2 support; Real View PiP; Wi-Fi liveview frequency adjustment; Beginner mode; Easy ACRO (Avata 2 + RC Motion 3) | 1.13.0 | [RN PDF p.15](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |

Notes as printed by DJI: the release notes give **two entries for v01.00.1400** (2026.04.23 and
2026.06.23); both are reproduced and not merged. The official release notes list **no v01.00.1100 or
v01.00.1200 for Goggles 3**; `01.00.1100` is a Goggles N3 number ([../n3-firmware.md](../n3-firmware.md)).
A published version never implies compatibility with this program.

**† Conflict note on the 2026-04-23 v01.00.1400 entry (kept as printed; unresolved).**
What DJI's Goggles 3 PDF explicitly lists (p.4, re-read 2026-12-20): firmware v01.00.1400,
date 2026.04.23, DJI Fly 1.21.0. What DJI's own **same-day aircraft bundle** lists: the Avata 360
v01.00.0200 notes of 2026-04-23 (same DJI Fly 1.21.0) pair with **Goggles 3 v01.00.1300**
([greyarro Avata 360 thread, post of 2026-04-24](https://community.greyarro.ws/t/dji-avata-360-firmware-updates/108213));
the same round-up's Neo 2 v01.00.0600 entry of that date also shows Goggles 3 as 1300
([heliguy April 2026](https://www.heliguy.com/blogs/posts/dji-firmware-updates-april-2026/)).
The independent sources examined corroborate the **2026-06-23 release of 1400**,
but none was found that independently confirms the 2026-04-23 entry —
the Avata 360 v01.00.0300 bundle of that date lists Goggles 3 1400 (greyarro thread above;
[coptrz](https://shop.coptrz.com/blogs/news/dji-avata-360-firmware-v01-00-0300-adds-4k-100fps-in-360-mode)),
and the version trackers list only the June 1400
([updatemystuff](https://updatemystuff.com/dji/dji-goggles-3),
[latestupdate.io](https://latestupdate.io/wares/dji:firmware:dji-goggles-3)). So the June entry
above stands corroborated and is **not** the April entry relisted. What remains unresolved:
whether the PDF page carries a DJI misprint or reflects an April release the aircraft-side notes
missed — no evidence establishes either, so no typo is asserted and the row stays as printed.
Goldfinv identified this entry as unconfirmed by the corroborating sources.
The PDF was subsequently retrieved and hash-verified; the discrepancy remains open. The compatibility rows below concern the firmware builds as reported by users (1400 units
of either date are not distinguishable).

## 2. Reported compatibility with this program (one row per report)

Status vocabulary: `works (upstream live)` = maintainer live check, with the date recorded where available; `works (reported)` /
`fails (reported)` = community report with a link;
`partial operation (reported)` = some functions work but end-to-end operation fails; `stopped safely` = a reported refusal at a safety check; `works with problems (reported)` = a picture is delivered but with named
impairments; `intermittent (reported)` = the picture starts and drops repeatedly;
`handshake failure (reported)` = the goggles answer nothing on USB before any install step;
`mixed / unit-dependent` = both work and failure reports exist for the same
firmware, kept as separate rows. These states are kept apart per row: an install refusal, a
handshake failure, intermittent picture loss and a working picture are different findings and are
not merged into each other. Evidence classes: EV-V (upstream live), EV-R (community report),
EV-C (code/docs at baseline), EV-U (unconfirmed). Every row is scoped to (firmware, program
version, host, unit); a report on version X does **not** establish behaviour of version Y.
Rows added in the third revision (2026-12-20) carry permalinks to the exact comments; the same
underlying run is counted once even when discussed in several threads.

| Firmware | Program | Host | Result | Reporter / date | Evidence | Source |
|---|---|---|---|---|---|---|
| 01.00.1400 | 1.2.0-era deploy | Windows (maintainer PC) | works (upstream live), ~100 fps + head tracking | maintainer 2026-11-28/29 | EV-V + EV-C | [deploy_goggles3.py:10](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py#L10) |
| 01.00.1400 | 1.3.0 | Windows, RTX 3070 laptop | works (upstream live) | maintainer 2026-12-02 | EV-V | [1.3.0 notes:93](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/releases/1.3.0.md#L93) |
| 01.00.1400 | 1.5.0 → 1.5.1 | Windows | 1.5.0 stopped at the first copy (stock `/data/local/tmp` state); 1.5.1 ran four sessions + two uninstalls | maintainer 2026-12-04 | EV-V | [STATUS.md](../STATUS.md) ("What 1.5.1 changes") |
| 01.00.1400 | 1.6.0 | Windows (maintainer PC; GPU not named on the cited live-check line) | works (upstream live), full G8 series | maintainer 2026-12-05 | EV-V | [STATUS.md](../STATUS.md) (live check of the built installer); [1.6.0 notes](../releases/1.6.0.md) |
| 01.00.1400 | 1.6.7 | Windows (maintainer PC, desk) | works (upstream live) | maintainer (1.6.7 live check; no run date in the record) | EV-V | [STATUS.md](../STATUS.md) LIVE-167; [1.6.7 notes](../releases/1.6.7.md) |
| not stated | 1.6.9 | Windows, NVIDIA PC (maintainer unit) | works (upstream live) | maintainer 2026-12-11 | EV-V | [STATUS.md](../STATUS.md) LIVE-169 (names the unit, not the firmware) |
| not stated | 1.7.0 | Windows, RTX 4090 (maintainer unit) | works (upstream live); 1 of 15 runs that evening stopped by a decoder stall (also 1 on 1.6.9) | maintainer 2026-12-12 | EV-V | [STATUS.md](../STATUS.md) LIVE-170; [1.7.0 notes](../releases/1.7.0.md) (RTX 4090; stall) |
| 01.00.1400 | 1.6 | Windows (bootavo's unit) | works (reported) after downgrading to 1400 from 1600/1300 with DJI Assistant 2 | bootavo 2026-12-06 | EV-R | [#79 comment](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) (reporter statement) |
| 01.00.1400 → 01.00.1600 (same unit) | 1.3.0 (then 1.3.2 after the update) | Windows (uLightMe's unit) | works (reported) on 1400 ("yesterday I was playing", the evening before the 2026-12-03 report); after the update to 1600 the first copy is refused on 1.3.0 and 1.3.2 — maintainer: "the clearest data point we have"; no word since the 2026-12-13 follow-up | uLightMe 2026-12-03 | EV-R | [#87](https://github.com/AndriiShramko/shramko-goggles-link/issues/87), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/87#issuecomment-7389039316), [2026-12-13 ask](https://github.com/AndriiShramko/shramko-goggles-link/issues/87#issuecomment-7662526258) |
| 01.00.1400 (refusal run before its 1600 update); same log later on 1600 and after a 1400 downgrade | 1.4.0 | Windows (fley8's unit) | stopped (reported): refused the first copy to `/data/local/tmp`; the unit had installed and worked on its first run — maintainer: "yours is the first report on 01.00.1400" and "the firmware number alone does not seem to decide it on your goggles"; the report also names a separate USB detection problem (not established); which version worked the first time was asked, not answered | fley8 2026-12-04 | EV-R | [#122](https://github.com/AndriiShramko/shramko-goggles-link/issues/122), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/122#issuecomment-7398200307), [reporter follow-up](https://github.com/AndriiShramko/shramko-goggles-link/issues/122#issuecomment-7398325306) |
| 01.00.1400 | from source (macOS launcher; released version not stated) | macOS 15.7.3 (24G419), M1 Max | works (reported): ~100 fps with x264; the 1.4.0 Mac package needs the quarantine workaround (#153) | Zeyphers 2026-12-04 | EV-R | [Discussion #113, Zeyphers row](https://github.com/AndriiShramko/shramko-goggles-link/discussions/113) |
| 01.00.1300 | 1.2.0 | Windows, AMD GPU (h264_amf, 100 fps per the #5 report) | works (reported): service mode, install, streaming; auto-recovery after a cable pull | wolfik958 2026-11-30 | EV-R | [#5](https://github.com/AndriiShramko/shramko-goggles-link/issues/5); credited in [1.3.0 notes:174](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/releases/1.3.0.md#L174) and [CONTRIBUTORS.md:129](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md#L129) (exact OS release / log details rest on the original #5 comment) |
| 01.00.1300 | PR #12 native Mac build (released version not stated) | macOS (the reporter's MacBook Pro, M4 Pro per the thread) | works (reported): "Tested for a couple of hours in FW 01.00.1300. Works really well and is stable." — maintainer in the same PR: "Two hours live in Uncrashed and Liftoff, with video, is the longest Mac session anyone has reported so far" | JF-Belanger 2026-12-01 | EV-R | [PR #12 body](https://github.com/AndriiShramko/shramko-goggles-link/pull/12), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/pull/12#issuecomment-7316946177) |
| 01.00.1300 | 1.6.4 | macOS, MacBook Pro (M4 Pro) | partial operation (reported): test pattern displayed successfully; screen casting failed | JF-Belanger 2026-12-07 | EV-R | [#12 comment](https://github.com/AndriiShramko/shramko-goggles-link/pull/12#issuecomment-7471028839); credited in [CONTRIBUTORS.md:169](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md#L169) |
| 01.00.1300 as first reported (title `01.00.13.00`); unit later matched to 1600 by the maintainer (inferred) | 1.3.1 / 1.3.2 | Windows 11, RTX 4070 Ti | fails (reported): first-copy push refused; scan `firmware=unknown table=none`; nothing changed | bootavo 2026-12-03 | EV-R | [#79](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) — initial report; see the 2026-12-04 comparison row below |
| 01.00.1300 and 01.00.1600 (same unit) | 1.3.x | Windows 11, RTX 4070 Ti (bootavo's unit) | fails (reported) on both builds — maintainer: the firmware version is not what decides it for this unit; cause unresolved | maintainer 2026-12-04 (on #79) | EV-R | [#79 maintainer comment](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) (two-build comparison; 1300 declared in the initial report, 1600 inferred) |
| 01.00.1500 | PR #64 macOS SCK sender branch (released version not stated) | macOS, M4 Max | works (reported): a run that held, recorded as such | mj-hwp (2026-12) | EV-C | [t2-s-stability.md:25](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/wip/train-plan/t2-s-stability.md#L25) citing [PR #64](https://github.com/AndriiShramko/shramko-goggles-link/pull/64) |
| 01.00.1500 | PR #13 sck branch build (released version not stated) | macOS 27.2, MacBook Air M4 | works (reported): "Tested: … DJI Goggles 3 fw 01.00.1500 (new firmware, works)", reporter-stated send-to-goggles-display timing of ~7-9 ms median (measurement methodology not independently verified) | kot-ezhva 2026-12-01 | EV-R | [PR #13 body](https://github.com/AndriiShramko/shramko-goggles-link/pull/13) |
| 01.00.1600 | 1.2.0-era macOS port | macOS 27.2.1, M1 Pro | works (reported): handshake, service mode, deploy, live picture | deanpayne-rgb, Nov 2026 | EV-R | [PR #8](https://github.com/AndriiShramko/shramko-goggles-link/pull/8) body; the same reporter dated the longest run at about 5 min on this pre-1.3 code in [PR #13](https://github.com/AndriiShramko/shramko-goggles-link/pull/13#issuecomment-7374298535) (2026-12-03) — counted once |
| 01.00.1600 | 1.3.1 | macOS (Apple Silicon) | fails (reported): watchdog push refused before the SELinux step | EmilEmilchen, Dec 2026 | EV-R | [#71](https://github.com/AndriiShramko/shramko-goggles-link/issues/71) |
| 01.00.1600 | 1.6.0 | Windows (the #71 unit — same reporter, refusal above stands for the macOS path) | works (reported): "Using 1.6.0 on Windows it works reliably now" | EmilEmilchen 2026-12-05 | EV-R | [#71 comment](https://github.com/AndriiShramko/shramko-goggles-link/issues/71#issuecomment-7436054039), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/71#issuecomment-7439620756) |
| 01.00.1600 | current main (`6b54814`), default ffmpeg/avfoundation capture | macOS 27.2.1, M1 Pro (the PR #8 unit) | works (reported): 75 s held, 6,650 frames, 0 dropped — maintainer read this as answering the firmware question from #9 for this unit; an earlier attempt on main reported the #71 watchdog refusal, and a freshly power-cycled run that day went through the full deploy (per his own note, his unit had earlier 1.2.0-era runs) | deanpayne-rgb 2026-12-03 | EV-R | [PR #13](https://github.com/AndriiShramko/shramko-goggles-link/pull/13#issuecomment-7375020909), [#71 data point](https://github.com/AndriiShramko/shramko-goggles-link/issues/71#issuecomment-7374508061) |
| 01.00.1600 (from 1500) | 1.4.0 fails; 1.2.0 worked | Windows 11 25H2, RTX 3050 | fails (reported) on 1.4.0: first-copy refusal; maintainer: 1.5.1 targets it, fix only tested on 1400 | sarnaone 2026-12-04 | EV-R | [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) |
| 01.00.1600 (number after the fix not stated) | 1.2.0, then 1.3.0 | Windows 10 26300, RTX 4090 | intermittent (reported): the picture starts and the goggles leave service mode about every 15-20 s (maintainer's line-by-line read of both logs; not a firmware-only cause — another 1600 unit runs Linux fine); after a reinstall of DJI Assistant 2 and re-flash of the goggles the newer versions work — closed 2026-12-13 as solved on the user side (on 1.6.9); cause not established | VoltagoSG 2026-11-30 | EV-R | [#9](https://github.com/AndriiShramko/shramko-goggles-link/issues/9), [maintainer read](https://github.com/AndriiShramko/shramko-goggles-link/issues/9#issuecomment-7352759181), [recovery](https://github.com/AndriiShramko/shramko-goggles-link/issues/9#issuecomment-7598254449), [close](https://github.com/AndriiShramko/shramko-goggles-link/issues/9#issuecomment-7662493479) |
| 01.00.1600 (number given in a follow-up comment) | 1.3.2 (1.4.0 run reported in #76) | Windows 11 26100, RTX 4070 Laptop | stopped (reported): refused the first copy; this unit's own 1.2.0 logs reached a picture before a PC-side capture error; maintainer: same case as #71/#79 | igoromelchuk997 2026-12-03 | EV-R | [#85](https://github.com/AndriiShramko/shramko-goggles-link/issues/85), [firmware](https://github.com/AndriiShramko/shramko-goggles-link/issues/85#issuecomment-7379806344), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/85#issuecomment-7417320790) |
| 01.00.1600 | 1.4 | Windows (bbrunobvn-cyber's unit; "G3 1600" as stated) | stopped (reported): service mode ok, then the first copy to `/data/local/tmp` refused; maintainer asked later whether any version showed a picture — no answer | bbrunobvn-cyber 2026-12-04 | EV-R | [#128](https://github.com/AndriiShramko/shramko-goggles-link/issues/128), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/128#issuecomment-7410676940) |
| 01.00.1600 (per the maintainer's reading of the reporter's "latest firmware update") | 1.4.0 | Windows, RTX 4050 Laptop | stopped (reported): refused the first copy of the watchdog; began right after the goggle update, "the same pattern as #131" | Dewey-byte 2026-12-04 | EV-R | [#136](https://github.com/AndriiShramko/shramko-goggles-link/issues/136), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/136#issuecomment-7423385059) |
| 01.00.1600 | Mac path (program version not stated in the report) | macOS 27.2.1, M2 Max | fails (reported): `handshake_ok: True`, VideoToolbox ok, but the test pattern does not appear — `GogglesLost` with repeated endpoint timeouts and a USB re-enumeration in the macOS log; maintainer asked for version and logs, no follow-up; not an install refusal | rbh-andy 2026-12-04 | EV-R | [#124](https://github.com/AndriiShramko/shramko-goggles-link/issues/124) |
| 01.00.1600 | PR #52 Linux port | Linux, x11grab + VAAPI | works (reported): 170 s live run that held | guy111a (2026-12) | EV-C | [t2-s-stability.md:23-24](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/wip/train-plan/t2-s-stability.md#L23) citing [PR #52](https://github.com/AndriiShramko/shramko-goggles-link/pull/52) |
| 01.00.1600 | PR #72 macOS branch build | macOS, M2 Max | works (reported): live run of that PR's version (maintainer note in #64) | shkurdado-a (2026-12) | EV-R | [PR #64 review text](https://github.com/AndriiShramko/shramko-goggles-link/pull/64), [PR #72](https://github.com/AndriiShramko/shramko-goggles-link/pull/72) |
| 01.00.1600 | 1.5.1 and 1.6.0 | Windows 11 (the #85 unit) | works (reported) on both: service mode, install and picture; while Uncrashed ran, fps fell to about 4-8 (separate, still open; the reporter later called 1.6.3 "much better" in the same thread) — maintainer: "the first confirmation we have that the picture now comes up on 1600" | igoromelchuk997 2026-12-05 | EV-R | [#76 1.5.1 report](https://github.com/AndriiShramko/shramko-goggles-link/issues/76#issuecomment-7438358449), [1.6.0 report](https://github.com/AndriiShramko/shramko-goggles-link/issues/76#issuecomment-7439655935), [maintainer](https://github.com/AndriiShramko/shramko-goggles-link/issues/76#issuecomment-7439620382) |
| 01.00.1600 | own build (goggles-link-mac around the unmodified 1.4.0 sender) | macOS 26.5.1 (25F80), M3 Pro | works (reported): ~100 fps with ScreenCaptureKit + VideoToolbox; maintainer: first M3 row in the hardware table | tinob-lgtm 2026-12-06 | EV-R | [Discussion #113, tinob-lgtm row](https://github.com/AndriiShramko/shramko-goggles-link/discussions/113) |
| 01.00.1600 | 1.6.4 and 1.6.5 | macOS 27.0.1 (26A434), M1 | works with problems (reported): automatic quality swings 100↔50 fps and brief stutters; macOS package installation issues; full reports in #153 | jonkers71 2026-12-09 | EV-R | [Discussion #113, jonkers71 row](https://github.com/AndriiShramko/shramko-goggles-link/discussions/113) |
| 01.00.1600 | 1.7.1 | Windows (maintainer PC) | works (upstream live); the pause of a Permanent analog did not work (fixed in 1.7.2) | maintainer 2026-12-14 | EV-V | [STATUS.md](../STATUS.md) LIVE-171 |
| 01.00.1600 | 1.7.2 | Windows 10 (maintainer PC) | works (upstream live) | maintainer 2026-12-14/15 | EV-V | [1.7.2 notes](../releases/1.7.2.md) ("Live check … 14 and 15 December 2026"); [STATUS.md](../STATUS.md) "What 1.7.2 changes" |
| 01.00.1600 | 1.8.0 | Windows (maintainer PC) | works (upstream live) | maintainer 2026-12-18 | EV-V | [STATUS.md](../STATUS.md) (1.8.0 live check); [1.8.0 notes](../releases/1.8.0.md) |
| 01.00.1600 | 1.8.1 | Windows, NVIDIA card (maintainer PC) | works (upstream live): the full G8 with the shipping installer (built from `9dba308`); the row keeps its material limitation — one stuck Stop after 360 DeoVR while streaming, seen once, listed under Known problems | maintainer 2026-12-19 | EV-V | [1.8.1 notes, "Live check"](https://github.com/AndriiShramko/shramko-goggles-link/blob/9cbd3ddcde1a225d4a753cf70a24b3c05ac68d44/docs/releases/1.8.1.md) (past this note's snapshot, so pinned to `9cbd3ddc`) |
| unknown build | 1.2.0 | Windows 10, Intel + RTX 5070 | stopped at `[1/6] SELinux permissive` when the safety check found no unique address match ("no known SELinux address fits"); the build was never named in the posted log | enriquetosabioiii 2026-11-30 | EV-R | [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6) |
| 01.00.1400 at the first report, 01.00.1600 after — the reporter's own correction (title says identity build "Jun 9 2026") | from source (`mac/goggles_link_mac.py`, repo `82e70b0`) | macOS 15.8.1 → 27.2.1, M1 Pro | handshake failure (reported, distinct from the install refusals): the goggles answered nothing on the DUML handshake; the failure persisted across the firmware, macOS, cable, port and power-cycle variations tested by the reporter; the reporter then found the needed DUML peers register only while the goggles have network activity (Wireless Streaming or OTG Wired Connection on) — with it on, the same unit deployed and mirrored ~50 fps; maintainer (2026-12-06): not yet verified by us, so not a program claim | bstxzq 2026-12-05/06 | EV-R | [#154](https://github.com/AndriiShramko/shramko-goggles-link/issues/154), [correction](https://github.com/AndriiShramko/shramko-goggles-link/issues/154#issuecomment-7448480672), [cause found](https://github.com/AndriiShramko/shramko-goggles-link/issues/154#issuecomment-7452358086), [D#113 row](https://github.com/AndriiShramko/shramko-goggles-link/discussions/113) |
| 01.00.1600 | tinkerglass mode (1.7.1+) | Windows | ecosystem note: tinkerglass validated on 1600 only | docs / mulasnet (#155) | EV-C | [TINKERGLASS.md:22](../TINKERGLASS.md) |

Reading the firmware column: `not stated` means the cited live record names the maintainer's unit
("this project's goggles") but not its firmware number, so the row is **not** a confirmation for
any particular build (the 1.6.9 and 1.7.0 checks). The 1.6.7 record names 01.00.1400 explicitly
but carries no run date. A report on version X never establishes behaviour of version Y; the
1.7.0 row keeps its material run limitation (one decoder-stall stop in the evening's 15 runs).
Rows added in the third revision keep the unit identity where the thread states it; where one
underlying run is discussed in two threads it is counted once and cited in both places (PR #8 /
PR #13, #85 / #76, #154 / Discussion #113).

## 3. Why reports differ (unit- and version-dependence)

- Until 1.5.0 the watchdog file was copied to `/data/local/tmp` **before** the SELinux step. On
  some units that folder is closed to the root shell while SELinux is enforcing, so the first
  copy is refused and the setup stops there (#71, #79, #85, #87, #128, #131, #136 — all on
  1600, except the 1300 declaration in #79; and #122, where the same refusal was reported on a
  1400 unit: the refusal is **not limited to 1300/1600 builds**). The program reports the refusal and stops the installation at that stage. ([FAQ.md](../FAQ.md) refusal entry; [STATUS.md](../STATUS.md) 1.5.1 block.)
- 1.5.1 reads the folder state first and copies **after** the SELinux step when needed. The
  maintainer verified this live on firmware 01.00.1400 (2026-12-04); it has not been verified by
  the maintainer on the reporting 1600 units. Two community confirmations on 1600 units came
  after: the #85 reporter saw the picture on 1.5.1 and 1.6.0 (#76, 2026-12-05 — maintainer:
  "the first confirmation we have that the picture now comes up on 1600"), and the #71 unit ran
  1.6.0 on Windows reliably (#71, 2026-12-05). These are reporter observations, not maintainer
  live checks.
- The per-unit cause is not established. Maintainer on #79 (2026-12-04): "on your goggles the
  refusal is the same on 01.00.1300 and on 01.00.1600, so the firmware version is not what
  decides it for your unit."
- Program version matters: on #131's unit 1.2.0 worked where 1.4.0 refused. The maintainer notes
  1.2.0 switched SELinux first and lacks the later safety watchdog, so it is not a recommendation.
- The SELinux step is a **conditional** safety check, not a blanket stop on unlisted firmware:
  outside `KNOWN_BUILDS` the program proceeds only if the structural search finds **exactly one**
  candidate address; if it finds none (or more than one) it refuses before changing anything.
  #6's posted log shows that refusal ("no known SELinux address fits") on a build that was never
  named — it does not establish that every unlisted build stops
  ([deploy_goggles3.py:419](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py#L419)).
  `KNOWN_BUILDS` itself is at
  [deploy_goggles3.py:46](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py#L46).
- A further reported failure class may be associated with device **state** rather than firmware version alone: on #154's unit the DUML handshake answered
  nothing while the goggles sat offline, and the reporter traced it to the needed peers registering
  only when the goggles have network activity (Wireless Streaming joined or OTG Wired Connection
  on); with it on, the same unit deployed and mirrored. Maintainer (2026-12-06): not yet verified
  by us, and not stated in the README until it holds on the maintainer's unit — recorded here as
  reported only ([#154](https://github.com/AndriiShramko/shramko-goggles-link/issues/154#issuecomment-7452358086)).
  deanpayne-rgb's unit shows the same shape from the other side: the #71 refusal once on main,
  a full pass after a fresh power-cycle the same day (rows above).

## 4. Firmware numbers: notation and model confusion

- Canonical form in registers and in the program: `01.00.XXXX`, as read by
  [`firmware_of()`](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py#L483).
  DJI prints `v01.00.XXXX` and dates `YYYY.MM.DD`.
- Variants seen in reports are recorded, not normalised: `01.00.13.00` in #79's title; the `v`
  prefix in DJI text.
- The **Goggles N3** shares the number style with its own series (`01.00.0500`, `0600`, `0900`,
  `1100`, `1300`): a report of "`01.00.1300`" can mean two different devices. See
  [../n3-firmware.md](../n3-firmware.md). A firmware number or shared USB identifier alone is insufficient to distinguish these models.
- **Integra** (`01.09.00.00`, [README:19](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/README.md#L19)) and **Goggles 2**
  (`01.13.00.00`, [README:336](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/README.md#L336); `01.11`,
  [research README:57](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/README.md#L57)) use other styles and are out of
  scope here; the README compatibility table covers them.

## 5. Not confirmed

1. **01.00.1500 on a released Windows version**: the only found reports are the two macOS
   branch-build runs (PR #64, recorded in the repo's stability plan; PR #13 body, 2026-12-01);
   no released-program Windows report found. Resolvable by a
   #38 test report from a 1500 unit.
2. **01.00.0100–01.00.1000**: published, no reports found in the issues, discussions and forks
   searched. Resolvable the same way (one #38 report per build).
3. Whether 1.5.1+ resolves the #131 unit's refusal: the reporter has not answered the
   2026-12-13 request. Resolvable by a follow-up run log from that unit.
4. The #6 unit's firmware build: the posted log excerpt does not name it. Resolvable by a
   `--scan-report` log (read-only) from that user, which names the firmware and the table state.
5. **Why some units refuse `/data/local/tmp` on the same build**: the maintainer states the cause
   is not known. Resolvable only by device-side research, outside this note.
6. **SELinux addresses for builds other than 1400**: separate hardware lane (#6, #38) with its own
   safety review; deliberately absent from this register.
7. Behaviour of current program versions (1.7.x/1.8.0) on a **1300** unit: the credited Windows
   test was 1.2.0 (#5) and the macOS report showed partial operation on 1.6.4 (#12); the maintainer asked for a
   re-run in #5 and none was posted. The #12 macOS comment does not name the macOS version.
8. Whether 1.5.1+ clears the first-copy refusal on the **#87, #122, #128 and #136 units**: the
   maintainer's 2026-12-13 follow-up asks had no answer as of this retrieval (2026-12-20). The
   #85 unit is excluded here — it already reported a picture on 1.5.1/1.6.0 (#76).
9. Whether the 1.6.0 works on the **#71 and #76 units still hold on 1.7.x/1.8.x**: no later
   report from those units (open point in goldfinv's cross-check; re-checked 2026-12-20).
10. **The #124 failure**: program version not stated, no follow-up to the maintainer's 2026-12-04
    questions; whether its `GogglesLost` is USB, macOS or firmware-side is not established.
11. **The Table 1 entry dated 2026-04-23 (†, section 1)**: whether the Goggles 3 PDF page and the
    same-day aircraft-bundle notes disagree through a DJI misprint or reflect a release the
    bundles missed — unresolved; no typo is asserted either way.

## 6. How to add a version or a report (maintenance)

- **New DJI firmware**: add a row to Table 1 from the new official release-notes PDF (link it,
  note the page and edition date in the URL); record version, both dates if printed twice, the
  change text, the DJI Fly pairing. Never infer compatibility from publication.
- **New compatibility report**: add a row to Table 2 with the fields of the
  [test-report template](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/.github/ISSUE_TEMPLATE/test_report.yml)
  (program version, goggles + firmware, PC/OS/GPU, result, log link), assign an evidence class
  (EV-V only for a maintainer live check), redact serials, paths and account names, keep it dated.
  Contradictory reports stay as separate rows; the Summary is only updated when a new row changes it.
- **Live testing** belongs to
  [#38](https://github.com/AndriiShramko/shramko-goggles-link/issues/38); adding a `KNOWN_BUILDS`
  entry is a separate safety-reviewed PR (#6's process). Nothing here is an instruction to run
  commands on goggles.
- When DJI republishes the release notes the edition date in the URL changes: re-check Table 1.

## Sources

Retrieved 2026-12-19 (pushes 1-2); items marked **[12-20]** were re-read or first read for the
third revision. Primary first; trackers are corroboration only.

1. DJI Goggles 3 Release Notes EN, edition 2026-10-20 (CDN PDF, SHA-256 above; re-downloaded,
   hash-checked and text-extracted page by page **[12-20]** — same file, p.3 = 2026.06.23/1400,
   p.4 = 2026.04.23/1400 as printed) — EV-D.
2. [DJI download centre — Goggles 3](https://www.dji.com/downloads/products/goggles-3) (re-read
   **[12-20]**: still lists the 20261020-edition PDF) — EV-D.
3. [DJI forum announcement thread 310626](https://forum.dji.com/thread-310626-1-1.html) (2026-10-20;
   read during the design fetches; the page serves a script challenge to non-browser clients —
   again 2026-12-20; thread 310624 likewise) — EV-D.
4. Same-day DJI bundle notes as reposted by pilots (the April conflict, section 1) **[12-20]** —
   EV-R corroboration:
   [greyarro Avata 360 thread](https://community.greyarro.ws/t/dji-avata-360-firmware-updates/108213)
   (posts 2026-04-24→2026-10-20; the 2026-04-23 bundle lists Goggles 3 v01.00.1300, the
   2026-06-23 one v01.00.1400, 2026-09-01 v01.00.1500, 2026-10-20 v01.00.1600),
   [heliguy April 2026 round-up](https://www.heliguy.com/blogs/posts/dji-firmware-updates-april-2026/)
   (both the Avata 360 v01.00.0200 and Neo 2 v01.00.0600 entries pair with Goggles 3 1300),
   [coptrz on Avata 360 v01.00.0300](https://shop.coptrz.com/blogs/news/dji-avata-360-firmware-v01-00-0300-adds-4k-100fps-in-360-mode)
   and
   [on v01.00.0600](https://shop.coptrz.com/blogs/news/dji-avata-360-v01-00-0600-september-2026-firmware)
   (1400 "arrived alongside" 2026-06-23; 1500 replaced "v01.00.1400 from June 2026").
5. Threads corroborating Table 1 (each matched against the PDF **[12-20]**):
   [greyarro Goggles 3 notes repost](https://community.greyarro.ws/t/dji-goggles-3-firmware-updates/76911)
   (0100-0900, dates and DJI Fly pairings agree; the 0500 post appeared 2024-10-25, printed date
   2024.10.18),
   [O4 Air Unit bundle thread](https://greyarro.ws/t/dji-o4-air-unit-firmware-updates/89522)
   (2025-01-09 bundle pairs Goggles 3 0700),
   [intofpv release thread 29330](https://intofpv.com/archive/index.php/thread-29330.html)
   (2025.10.30, v01.00.1000, DJI Fly 1.19.0) — EV-R.
6. Report threads behind Table 2 (reporters credited in their rows):
   [#5](https://github.com/AndriiShramko/shramko-goggles-link/issues/5) (wolfik958),
   [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6),
   [#9](https://github.com/AndriiShramko/shramko-goggles-link/issues/9) (VoltagoSG) **[12-20]**,
   [PR #12](https://github.com/AndriiShramko/shramko-goggles-link/pull/12) — a **pull request**,
   not an issue; the earlier issue-style link here was wrong (JF-Belanger, macOS 1300) **[12-20]**,
   [PR #13](https://github.com/AndriiShramko/shramko-goggles-link/pull/13) (kot-ezhva,
   deanpayne-rgb comments) **[12-20]**,
   [PR #8](https://github.com/AndriiShramko/shramko-goggles-link/pull/8) (deanpayne-rgb),
   [#38](https://github.com/AndriiShramko/shramko-goggles-link/issues/38),
   [#71](https://github.com/AndriiShramko/shramko-goggles-link/issues/71) (EmilEmilchen),
   [#76](https://github.com/AndriiShramko/shramko-goggles-link/issues/76) (report thread opened
   by the maintainer; the 1.5.1/1.6.0 runs are igoromelchuk997's) **[12-20]**,
   [#79](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) (bootavo),
   [#85](https://github.com/AndriiShramko/shramko-goggles-link/issues/85) (igoromelchuk997)
   **[12-20]**,
   [#87](https://github.com/AndriiShramko/shramko-goggles-link/issues/87) (uLightMe) **[12-20]**,
   [#122](https://github.com/AndriiShramko/shramko-goggles-link/issues/122) (fley8) **[12-20]**,
   [#124](https://github.com/AndriiShramko/shramko-goggles-link/issues/124) (rbh-andy) **[12-20]**,
   [#128](https://github.com/AndriiShramko/shramko-goggles-link/issues/128) (bbrunobvn-cyber)
   **[12-20]**,
   [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) (sarnaone),
   [#136](https://github.com/AndriiShramko/shramko-goggles-link/issues/136) (Dewey-byte)
   **[12-20]**,
   [#154](https://github.com/AndriiShramko/shramko-goggles-link/issues/154) (bstxzq) **[12-20]**,
   [PR #52](https://github.com/AndriiShramko/shramko-goggles-link/pull/52) (guy111a),
   [PR #64](https://github.com/AndriiShramko/shramko-goggles-link/pull/64) (mj-hwp),
   [PR #72](https://github.com/AndriiShramko/shramko-goggles-link/pull/72) (shkurdado-a),
   [Discussion #113 hardware table](https://github.com/AndriiShramko/shramko-goggles-link/discussions/113)
   (Zeyphers, tinob-lgtm, jonkers71, bstxzq rows; Canaill51's 2026-12-12 row is a Goggles Integra
   and outside this note's scope) **[12-20]** — EV-R / EV-C.
7. Repository at baseline `52c0b482`:
   [README](../../README.md) ("Many pilots use it on Goggles 3 (firmware 01.00.1300, 1400 and 1600)"),
   [STATUS.md](../STATUS.md), [CONTRIBUTORS.md](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md)
   (wolfik958 :129; JF-Belanger :169), [releases/1.3.0.md](../releases/1.3.0.md),
   [releases/1.6.0.md](../releases/1.6.0.md), [releases/1.6.7.md](../releases/1.6.7.md),
   [releases/1.7.0.md](../releases/1.7.0.md), [releases/1.7.2.md](../releases/1.7.2.md),
   [releases/1.8.0.md](../releases/1.8.0.md), [1.8.1 notes at `9cbd3ddc`](https://github.com/AndriiShramko/shramko-goggles-link/blob/9cbd3ddcde1a225d4a753cf70a24b3c05ac68d44/docs/releases/1.8.1.md),
   [TINKERGLASS.md](../TINKERGLASS.md),
   [n3-firmware.md](../n3-firmware.md), [FAQ.md](../FAQ.md),
   [wip/train-plan/t2-s-stability.md](../wip/train-plan/t2-s-stability.md),
   [orchestrator/deploy_goggles3.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py) — EV-C / EV-V.
8. Secondary trackers and press (corroboration only; re-read **[12-20]**):
   [updatemystuff](https://updatemystuff.com/dji/dji-goggles-3) and
   [latestupdate.io](https://latestupdate.io/wares/dji:firmware:dji-goggles-3) — both list 1400 as
   released 2026-06-23 and carry **no April 1400 entry**;
   [dronedj, "DJI updates four FPV goggle models"](https://dronedj.com/2026/10/23/dji-fpv-goggle-firmware-update/)
   (published 2026-10-24; covers Goggles 3 1600 + DJI Fly 1.21.16). The previous revision's
   dronedj link (`.../2026/10/23/dji-goggles-3-firmware-update/`) 301-redirects to a 2024-11-14
   article about the 0600 release and has been replaced. — EV-R.
9. Contributor review **[12-20]**: [goldfinv's cross-check on #28](https://github.com/AndriiShramko/shramko-goggles-link/issues/28#issuecomment-7874748002)
   (2026-12-19), posted to this PR [here](https://github.com/AndriiShramko/shramko-goggles-link/pull/412#issuecomment-7874756745)
   — the starting point for items 4-6 above. Every finding was re-verified against the original
   thread before being folded in; where this note's reading differs from the cross-check's
   summary, the thread's own wording was followed (see #154's later correction in Table 2).

Contributor names above are public GitHub attributions from the linked threads; personal paths,
serials and account data were left out or redacted, as the repo's research rules require.
Thanks to @goldfinv for independently cross-checking the firmware register,
identifying the conflicting April 2026 release information and bringing additional
compatibility reports to our attention. The original reporters are credited alongside
their observations. The maintainer's live checks are credited to AndriiShramko
as `works (upstream live)`.
