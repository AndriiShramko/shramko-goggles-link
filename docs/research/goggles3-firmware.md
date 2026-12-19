# DJI Goggles 3 firmware: public versions and reported compatibility

Research note for [issue #28](https://github.com/AndriiShramko/shramko-goggles-link/issues/28).
Snapshot: upstream `main` @ `52c0b482` (2026-12-18), program version 1.8.0; sources retrieved
2026-12-19. Research notes are background, not a support promise: the current support statement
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
  unit after an Assistant-2 downgrade to 1400 (#79, bootavo). The only build tabled in
  `KNOWN_BUILDS` in the code.
- **01.00.1300** — works (reported) on 1.2.0 (Windows, AMD, #5; credited in the
  [1.3.0 notes](../releases/1.3.0.md)); on macOS an M4 Mac on 1.6.4 showed the test pattern but
  not the screen (#12, JF-Belanger). #79 first reported a 1.3.x refusal as 1300; the maintainer
  later matched that unit to 1600 (inferred); the reporter then said the refusal is the same on 1300
  and 1600, and on 2026-12-04 the maintainer concluded that the firmware version is not what decides
  it for that unit — the cause is unresolved. The initial report and the later
  comparison stay separately visible below.
- **01.00.1600** — mixed / unit-dependent on older program versions (1.2.0–1.4.0-era refusals
  #71/#79/#131 next to successes #8/#52/#72); works (upstream live) on 1.7.1 (2026-12-14),
  1.7.2 (2026-12-14/15) and 1.8.0 (2026-12-18). tinkerglass is validated on 1600 only
  ([TINKERGLASS](../TINKERGLASS.md)).
- **01.00.1500** — published 2026-09-01; one macOS branch-build success is recorded in the repo's
  own stability plan (mj-hwp, PR #64); no report on a released Windows version found → mostly unknown.
- **01.00.0100 – 01.00.1000** — published; no reports found → unknown / not tested.
- On #6's unit (build never named) the program stopped at the SELinux step when the safety check
  found no unique address match — a conditional refusal, not a guarantee that every unlisted build
  stops. Adding a build to `KNOWN_BUILDS` is the separate, safety-reviewed lane of
  [#38](https://github.com/AndriiShramko/shramko-goggles-link/issues/38) and #6 — not this note.

## 1. Published firmware versions (DJI release notes)

Source: the official DJI Goggles 3 release-notes PDF, edition 2026-10-20
([CDN link](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf),
SHA-256 `4726b2caef2de8427f401ac358824b9ec7e840d46be8a285a230efce59487e26`, re-downloaded and
verified 2026-12-19), one page per release; EV-D. The table reproduces **15 dated entries (14 distinct version
numbers)** — v01.00.1400 appears twice, with two dates. The DJI
[download centre](https://www.dji.com/downloads/products/goggles-3) lists this edition as current.

| Version | Released (DJI / ISO) | What changed (DJI release notes) | DJI Fly | Source |
|---|---|---|---|---|
| 01.00.1600 | 2026.10.20 / 2026-10-20 | Fixed some known issues | 1.21.16 | [RN PDF p.1](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1500 | 2026.09.01 / 2026-09-01 | Fixed some known issues | 1.21.10 | [RN PDF p.2](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1400 | 2026.06.23 / 2026-06-23 | Fixed some known issues | 1.21.4 | [RN PDF p.3](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
| 01.00.1400 | 2026.04.23 / 2026-04-23 | Fixed some known issues (same version number, earlier date) | 1.21.0 | [RN PDF p.4](https://terra-1-g.djicdn.com/6189933d30024fc1b331bffe4fe41837/goggles-3/RN/20261020/DJI_Goggles_3_Release_Notes_EN.pdf) |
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

## 2. Reported compatibility with this program (one row per report)

Status vocabulary: `works (upstream live)` = maintainer live check, with the date recorded where available; `works (reported)` /
`fails (reported)` = community report with a link; `stopped safely` = the program refused before
changing anything; `mixed / unit-dependent` = both work and failure reports exist for the same
firmware, kept as separate rows. Evidence classes: EV-V (upstream live), EV-R (community report),
EV-C (code/docs at baseline), EV-U (unconfirmed). Every row is scoped to (firmware, program
version, host, unit); a report on version X does **not** establish behaviour of version Y.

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
| 01.00.1300 | 1.2.0 | Windows, AMD GPU (h264_amf, 100 fps per the #5 report) | works (reported): service mode, install, streaming; auto-recovery after a cable pull | wolfik958 2026-11-30 | EV-R | [#5](https://github.com/AndriiShramko/shramko-goggles-link/issues/5); credited in [1.3.0 notes:174](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/releases/1.3.0.md#L174) and [CONTRIBUTORS.md:129](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md#L129) (exact OS release / log details rest on the original #5 comment) |
| 01.00.1300 | 1.6.4 | macOS, MacBook Pro (M4 Pro) | fails (reported): "Test pattern works. Screen casting does not." | JF-Belanger 2026-12-07 | EV-R | [#12 comment](https://github.com/AndriiShramko/shramko-goggles-link/pull/12#issuecomment-7471028839); credited in [CONTRIBUTORS.md:169](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md#L169) |
| 01.00.1300 as first reported (title `01.00.13.00`); unit later matched to 1600 by the maintainer (inferred) | 1.3.1 / 1.3.2 | Windows 11, RTX 4070 Ti | fails (reported): first-copy push refused; scan `firmware=unknown table=none`; nothing changed | bootavo 2026-12-03 | EV-R | [#79](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) — initial report; see the 2026-12-04 comparison row below |
| 01.00.1300 and 01.00.1600 (same unit) | 1.3.x | Windows 11, RTX 4070 Ti (bootavo's unit) | fails (reported) on both builds — maintainer: the firmware version is not what decides it for this unit; cause unresolved | maintainer 2026-12-04 (on #79) | EV-R | [#79 maintainer comment](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) (two-build comparison; 1300 declared in the initial report, 1600 inferred) |
| 01.00.1500 | PR #64 macOS SCK sender branch (released version not stated) | macOS, M4 Max | works (reported): a run that held, recorded as such | mj-hwp (2026-12) | EV-C | [t2-s-stability.md:25](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/wip/train-plan/t2-s-stability.md#L25) citing [PR #64](https://github.com/AndriiShramko/shramko-goggles-link/pull/64) |
| 01.00.1600 | 1.2.0-era macOS port | macOS 27.2.1, M1 Pro | works (reported): handshake, service mode, deploy, live picture | deanpayne-rgb, Nov 2026 | EV-R | [PR #8](https://github.com/AndriiShramko/shramko-goggles-link/pull/8) body |
| 01.00.1600 | 1.3.1 | macOS (Apple Silicon) | fails (reported): watchdog push refused before the SELinux step | EmilEmilchen, Dec 2026 | EV-R | [#71](https://github.com/AndriiShramko/shramko-goggles-link/issues/71) |
| 01.00.1600 (from 1500) | 1.4.0 fails; 1.2.0 worked | Windows 11 25H2, RTX 3050 | fails (reported) on 1.4.0: first-copy refusal; maintainer: 1.5.1 targets it, fix only tested on 1400 | sarnaone 2026-12-04 | EV-R | [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) |
| 01.00.1600 | PR #52 Linux port | Linux, x11grab + VAAPI | works (reported): 170 s live run that held | guy111a (2026-12) | EV-C | [t2-s-stability.md:23-24](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/wip/train-plan/t2-s-stability.md#L23) citing [PR #52](https://github.com/AndriiShramko/shramko-goggles-link/pull/52) |
| 01.00.1600 | PR #72 macOS branch build | macOS, M2 Max | works (reported): live run of that PR's version (maintainer note in #64) | shkurdado-a (2026-12) | EV-R | [PR #64 review text](https://github.com/AndriiShramko/shramko-goggles-link/pull/64), [PR #72](https://github.com/AndriiShramko/shramko-goggles-link/pull/72) |
| 01.00.1600 | 1.7.1 | Windows (maintainer PC) | works (upstream live); the pause of a Permanent analog did not work (fixed in 1.7.2) | maintainer 2026-12-14 | EV-V | [STATUS.md](../STATUS.md) LIVE-171 |
| 01.00.1600 | 1.7.2 | Windows 10 (maintainer PC) | works (upstream live) | maintainer 2026-12-14/15 | EV-V | [1.7.2 notes](../releases/1.7.2.md) ("Live check … 14 and 15 December 2026"); [STATUS.md](../STATUS.md) "What 1.7.2 changes" |
| 01.00.1600 | 1.8.0 | Windows (maintainer PC) | works (upstream live) | maintainer 2026-12-18 | EV-V | [STATUS.md](../STATUS.md) (1.8.0 live check); [1.8.0 notes](../releases/1.8.0.md) |
| unknown build | 1.2.0 | Windows 10, Intel + RTX 5070 | stopped at `[1/6] SELinux permissive` when the safety check found no unique address match ("no known SELinux address fits"); the build was never named in the posted log | enriquetosabioiii 2026-11-30 | EV-R | [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6) |
| 01.00.1600 | tinkerglass mode (1.7.1+) | Windows | ecosystem note: tinkerglass validated on 1600 only | docs / mulasnet (#155) | EV-C | [TINKERGLASS.md:22](../TINKERGLASS.md) |

Reading the firmware column: `not stated` means the cited live record names the maintainer's unit
("this project's goggles") but not its firmware number, so the row is **not** a confirmation for
any particular build (the 1.6.9 and 1.7.0 checks). The 1.6.7 record names 01.00.1400 explicitly
but carries no run date. A report on version X never establishes behaviour of version Y; the
1.7.0 row keeps its material run limitation (one decoder-stall stop in the evening's 15 runs).

## 3. Why reports differ (unit- and version-dependence)

- Until 1.5.0 the watchdog file was copied to `/data/local/tmp` **before** the SELinux step. On
  some units that folder is closed to the root shell while SELinux is enforcing, so the first
  copy is refused and the setup stops there (#71, #79, #85, #87, #131). The program then changes
  nothing and says so. ([FAQ.md](../FAQ.md) refusal entry; [STATUS.md](../STATUS.md) 1.5.1 block.)
- 1.5.1 reads the folder state first and copies **after** the SELinux step when needed. The
  maintainer verified this live on firmware 01.00.1400 (2026-12-04); it has not been verified by
  the maintainer on the reporting 1600 units.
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

## 4. Firmware numbers: notation and model confusion

- Canonical form in registers and in the program: `01.00.XXXX`, as read by
  [`firmware_of()`](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py#L483).
  DJI prints `v01.00.XXXX` and dates `YYYY.MM.DD`.
- Variants seen in reports are recorded, not normalised: `01.00.13.00` in #79's title; the `v`
  prefix in DJI text.
- The **Goggles N3** shares the number style with its own series (`01.00.0500`, `0600`, `0900`,
  `1100`, `1300`): a report of "`01.00.1300`" can mean two different devices. See
  [../n3-firmware.md](../n3-firmware.md). A USB ID or a bare number never identifies a model.
- **Integra** (`01.09.00.00`, [README:19](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/README.md#L19)) and **Goggles 2**
  (`01.13.00.00`, [README:336](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/README.md#L336); `01.11`,
  [research README:57](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/docs/research/README.md#L57)) use other styles and are out of
  scope here; the README compatibility table covers them.

## 5. Not confirmed

1. **01.00.1500 on a released Windows version**: the only found report is the macOS PR #64 branch
   run recorded in the repo's stability plan; no released-program report found. Resolvable by a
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
   test was 1.2.0 (#5) and the macOS report was a 1.6.4 failure (#12); the maintainer asked for a
   re-run in #5 and none was posted. The #12 macOS comment does not name the macOS version.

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

All retrieved 2026-12-19. Primary first; trackers are corroboration only.

1. DJI Goggles 3 Release Notes EN, edition 2026-10-20 (CDN PDF, SHA-256 above) — EV-D.
2. [DJI download centre — Goggles 3](https://www.dji.com/downloads/products/goggles-3) — EV-D.
3. [DJI forum announcement thread 310626](https://forum.dji.com/thread-310626-1-1.html) (2026-10-20;
   read during the design fetches; the page serves a script challenge to non-browser clients) — EV-D.
4. Issues/PRs: [#5](https://github.com/AndriiShramko/shramko-goggles-link/issues/5) (wolfik958),
   [#6](https://github.com/AndriiShramko/shramko-goggles-link/issues/6),
   [#12](https://github.com/AndriiShramko/shramko-goggles-link/issues/12) (JF-Belanger, macOS 1300),
   [PR #8](https://github.com/AndriiShramko/shramko-goggles-link/pull/8) (deanpayne-rgb),
   [#38](https://github.com/AndriiShramko/shramko-goggles-link/issues/38),
   [#71](https://github.com/AndriiShramko/shramko-goggles-link/issues/71) (EmilEmilchen),
   [#79](https://github.com/AndriiShramko/shramko-goggles-link/issues/79) (bootavo),
   [#131](https://github.com/AndriiShramko/shramko-goggles-link/issues/131) (sarnaone),
   [PR #52](https://github.com/AndriiShramko/shramko-goggles-link/pull/52) (guy111a),
   [PR #64](https://github.com/AndriiShramko/shramko-goggles-link/pull/64) (mj-hwp),
   [PR #72](https://github.com/AndriiShramko/shramko-goggles-link/pull/72) (shkurdado-a) — EV-R / EV-C.
5. Repository at baseline `52c0b482`:
   [README](../../README.md) ("Many pilots use it on Goggles 3 (firmware 01.00.1300, 1400 and 1600)"),
   [STATUS.md](../STATUS.md), [CONTRIBUTORS.md](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/CONTRIBUTORS.md)
   (wolfik958 :129; JF-Belanger :169), [releases/1.3.0.md](../releases/1.3.0.md),
   [releases/1.6.0.md](../releases/1.6.0.md), [releases/1.6.7.md](../releases/1.6.7.md),
   [releases/1.7.0.md](../releases/1.7.0.md), [releases/1.7.2.md](../releases/1.7.2.md),
   [releases/1.8.0.md](../releases/1.8.0.md), [TINKERGLASS.md](../TINKERGLASS.md),
   [n3-firmware.md](../n3-firmware.md), [FAQ.md](../FAQ.md),
   [wip/train-plan/t2-s-stability.md](../wip/train-plan/t2-s-stability.md),
   [orchestrator/deploy_goggles3.py](https://github.com/AndriiShramko/shramko-goggles-link/blob/52c0b48274dfc5f0010b4bfc2347fa225ebf4137/orchestrator/deploy_goggles3.py) — EV-C / EV-V.
6. Secondary trackers (corroboration only):
   [updatemystuff](https://updatemystuff.com/dji/dji-goggles-3),
   [latestupdate.io](https://latestupdate.io/wares/dji:firmware:dji-goggles-3),
   [dronedj.com 2026-10-23](https://dronedj.com/2026/10/23/dji-goggles-3-firmware-update/) — EV-R.
   Trackers list the 1300→1400 step as 2026-06-23; the PDF additionally carries a 2026-04-23
   v1400 entry, reproduced as printed.

Contributor names above are public GitHub attributions from the linked threads; personal paths,
serials and account data were left out or redacted, as the repo's research rules require.
