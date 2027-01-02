<!-- SEO/GEO keywords: DJI Goggles 3 as a PC monitor, DJI Goggles 3 PC display over USB,
     fly an FPV simulator in DJI Goggles 3, mirror PC screen to DJI Goggles 3, head tracking,
     no HDMI input on DJI goggles, USB video to DJI goggles, NVENC H.264 1080p,
     use DJI goggles as a second monitor, DJI Goggles Integra PC screen (supported since 1.6.1), Goggles 2 (experimental),
     ShramkoGSFPV FPV drone simulator in goggles -->

# Shramko Goggles Link

> Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI (SZ DJI Technology Co., Ltd.) or any of its affiliates. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra and DJI Goggles N3 are trademarks of their owner; they are used here only to say which goggles this tool works with.

<img src="packaging/icon/shramko-goggles-link.png" alt="Shramko Goggles Link icon: goggles with a PC screen in the visor and a USB cable" width="96" align="right">

**Mirror your PC screen into DJI Goggles 3 or DJI Goggles Integra over the USB cable — fly any FPV simulator in your goggles, with head tracking on Goggles 3. Free and open source.** No HDMI input, no capture card: one launcher turns your monitor into a USB display for the goggles and streams it at 1080p, up to 100 fps.

Translations of the user part: [Français](docs/i18n/README.fr.md) · [Nederlands](docs/i18n/README.nl.md) · [Türkçe](docs/i18n/README.tr.md) · [Italiano](docs/i18n/README.it.md) · [Español](docs/i18n/README.es.md) · [简体中文](docs/i18n/README.zh-Hans.md) · [Magyar](docs/i18n/README.hu.md) · [Polski](docs/i18n/README.pl.md) · [বাংলা](docs/i18n/README.bn.md).

**Talk to us on [Discord](https://discord.gg/rRDyyAXRv5):** ask, show your flight, meet the other pilots.

**Works on DJI Goggles 3 and DJI Goggles Integra.** Many pilots use it on Goggles 3 (firmware 01.00.1300, 1400 and 1600); on Integra it was run by us and by Canaill51 (firmware 01.09.00.00). Free and open source.

On Goggles 3 the program uses the goggles' own service mode and puts a small receiver on them; when you close it, the goggles return to the DJI screen by themselves. On Integra it uses the goggles' own DJI Virtual Flight screen and installs nothing on them. [How it works and what to know →](docs/warnings.md)

<sub>Using it means accepting the terms of use: free open-source software (AGPL-3.0), provided as is, used at your own risk. [Terms →](docs/warnings.md#terms-of-use)</sub>

**▶ Download the ready-to-run installer and see everything it does → https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/**

**▶ Analog receiver (alpha, at your own risk):** the sister project's one-click package. Get it through the program: the Analog FPV panel (the "Analog FPV in your goggles" button) installs the version the program recommends, so you do not pick a file by hand. The older release `v0.3.1-alpha-oneclick` is marked old there and is not linked here. To read the notes of every release, see the [list of releases of the analog project](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases). Read its SAFETY.md and DISCLAIMER.md first (limits are in the analog project note below).

**▶ Watch it work — 35 s demo, DJI Goggles 3 plugged into a PC: https://youtu.be/kaMC9F0RkKg**

[![Shramko Goggles Link demo: the Windows desktop inside DJI Goggles 3 over USB](https://img.youtube.com/vi/kaMC9F0RkKg/maxresdefault.jpg)](https://youtu.be/kaMC9F0RkKg)

> **Status (v1.10.5; the notes are in [docs/releases/1.10.5.md](docs/releases/1.10.5.md); 1.10.4: [docs/releases/1.10.4.md](docs/releases/1.10.4.md); 1.10.3: [docs/releases/1.10.3.md](docs/releases/1.10.3.md); 1.10.2: [docs/releases/1.10.2.md](docs/releases/1.10.2.md); 1.10.1: [docs/releases/1.10.1.md](docs/releases/1.10.1.md); 1.10.0: [docs/releases/1.10.0.md](docs/releases/1.10.0.md); 1.9.1: [docs/releases/1.9.1.md](docs/releases/1.9.1.md); 1.9.0: [docs/releases/1.9.0.md](docs/releases/1.9.0.md); 1.8.7: [docs/releases/1.8.7.md](docs/releases/1.8.7.md); 1.8.6: [docs/releases/1.8.6.md](docs/releases/1.8.6.md); 1.8.5: [docs/releases/1.8.5.md](docs/releases/1.8.5.md); 1.8.4: [docs/releases/1.8.4.md](docs/releases/1.8.4.md); 1.8.3: [docs/releases/1.8.3.md](docs/releases/1.8.3.md); 1.8.2: [docs/releases/1.8.2.md](docs/releases/1.8.2.md); 1.8.1: [docs/releases/1.8.1.md](docs/releases/1.8.1.md); 1.8.0: [docs/releases/1.8.0.md](docs/releases/1.8.0.md); 1.7.3: [docs/releases/1.7.3.md](docs/releases/1.7.3.md); 1.7.2: [docs/releases/1.7.2.md](docs/releases/1.7.2.md); 1.7.1: [docs/releases/1.7.1.md](docs/releases/1.7.1.md); 1.7.0: [docs/releases/1.7.0.md](docs/releases/1.7.0.md); 1.6.9: [docs/releases/1.6.9.md](docs/releases/1.6.9.md); 1.6.8: [docs/releases/1.6.8.md](docs/releases/1.6.8.md); 1.6.7: [docs/releases/1.6.7.md](docs/releases/1.6.7.md); 1.6.6: [docs/releases/1.6.6.md](docs/releases/1.6.6.md); 1.6.5: [docs/releases/1.6.5.md](docs/releases/1.6.5.md); 1.6.4: [docs/releases/1.6.4.md](docs/releases/1.6.4.md); 1.6.3: [docs/releases/1.6.3.md](docs/releases/1.6.3.md); 1.6.2: [docs/releases/1.6.2.md](docs/releases/1.6.2.md)):** works live on **DJI Goggles 3** and on **DJI Goggles Integra**. The last full live check of a built installer on Goggles 3 is the 1.6.0 one (one unit, firmware 01.00.1400, 2026-12-05: from zero after a power cycle the window was ready in 3.8 s, Start to picture took 29 s, Stop 4.3 s; a series in one power cycle and two 5-minute sessions ended with the goggles back to their own state; details in [docs/releases/1.6.0.md](docs/releases/1.6.0.md) and [docs/STATUS.md](docs/STATUS.md)); a 1.6.1 candidate was run on the same Goggles 3 and passed the checks of the program window. Integra: the built installer showed a picture at 54-77 fps on our own Integra, and Canaill51 ran the released 1.6.5 on his (firmware 01.09.00.00), so it is supported and no longer called experimental. **Goggles 2** stays **experimental**: the window starts it only from the Goggles screen after a risk box is ticked: try it and tell us (see [below](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). The PC monitor shows inside the goggles over USB, 1080p, 50 or 100 fps (99 sent per second in a 60 s run with 1.4.0; 40-50 received with a simulator in front); on Goggles 3 with head tracking, on Integra without. Requires **Windows 10/11 64-bit**. Goggles 3 need **no DJI software**; Integra and Goggles 2 need a USB driver, and since 1.8.7 the program binds WinUSB itself after one Windows prompt when none is present, so DJI Assistant 2 is no longer required ("Restore USB" gives the driver back). On AMD or Intel graphics? Tell us how it runs. The download is one file with its version in the name, `ShramkoGogglesLink-Setup-<version>.exe`.

> **🍎 macOS (unofficial port):** mirror your Mac screen into DJI Goggles 3 using Apple's hardware encoder, at ~100 fps / 1080p with head tracking. A beta package, 1.8.0, is on the [download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/): try it and tell us, on an Intel Mac too. jonkers71 ran the earlier 1.6.5 package on goggles on a Mac with an Apple chip. Setup and usage are in **[mac/README.md](mac/README.md)**. Have a Mac and want to help? [#263](https://github.com/AndriiShramko/shramko-goggles-link/issues/263) takes ten minutes and no code; more tasks are in [CONTRIBUTING](CONTRIBUTING.md). The port itself was tested on Apple Silicon (M1 Pro), macOS 15+, Goggles 3 firmware 01.00.1600.

> **🐧 Linux (experimental):** a launcher you run from source, for DJI Goggles 3 only: X11, and Wayland with `--capture pipewire`. Try it and tell us. Start here: **[linux/README.md](linux/README.md)**.

---

> **Community team:** contributors build the Mac and Linux versions and work on Goggles 2 and N3; each becomes official after a check. Integra is supported since 1.6.1. The N3 is in beta in the window since 1.7.2 (firmware 01.00.0900; it starts only after you accept its warning; community testers got a picture on some N3 firmware: try it and tell us; [firmware notes](docs/n3-firmware.md)). Owners can also help the research with the [experimental tools](docs/warnings.md#dji-goggles-n3-experimental-tools) (off by default) — [meet the team](#build-it-with-us-the-team) and join.
>
> **🤝 Help build it with your AI agent — no programming needed.** Every open issue has a level: [$20 chat plan](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+20%24-chat%22) (research, tests on your goggles, translations), [coding agent ~$100](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-100%22), [top-plan agent](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+agent-200%22), [pro](https://github.com/AndriiShramko/shramko-goggles-link/issues?q=is%3Aopen+label%3A%22level%3A+pro%22). Every contributor is credited. Start here: **[the guide](https://github.com/AndriiShramko/shramko-goggles-link/discussions/55)** and [CONTRIBUTING.md](CONTRIBUTING.md#start-here-contribute-with-your-ai-agent).

> **Research: goggles picture to a PC or phone.** Help wanted: the first code, [a Goggles 3 recorder for Windows](tools/goggles-recv/README.md), has not been tried on real goggles yet. See [the plan](docs/goggles-to-device/PLAN.md) and [a ready prompt](docs/goggles-to-device/AGENT_PROMPT.md) for your own coding agent and your own goggles.

> **Analog FPV in DJI Goggles 3 — the sister project [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link).** Its alpha shows the picture of an analog 5.8 GHz drone camera inside Goggles 3 **in colour, with the flight controller's OSD**, received by the goggles' own radio (firmware 01.00.1600: v0.5.4; 01.00.1400: v0.4.x). Install it from the Analog FPV panel of this program (Keep first since 1.8.0). Goggles 2 and N3: an experimental Try in [v0.6.0-alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/v0.6.0-alpha), not run by us yet, testers wanted. Use at your own risk and read its SAFETY.md and DISCLAIMER.md first. [The analog page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/#analog) · [help with your own AI agent](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/contribute/README.md) · [what works and what doesn't](https://github.com/AndriiShramko/shramko-analog-fpv-link/blob/main/docs/KNOWLEDGE.md).

## Which goggles, what works

**Works:** released and checked by us on our own goggles. **Beta:** released and works for some people already: try it and tell us how it goes on yours. **In progress:** a branch or pull request exists, not released yet. **Planned:** no code yet, a task or research. **—:** not planned.

| What | Goggles 3 | Integra | Goggles 2 | Goggles N3 | FPV Goggles V1/V2 |
|---|---|---|---|---|---|
| PC screen in the goggles (any game, simulator, video) | **Works** (1.8.0; firmware 01.00.1300, 1400, 1600) | **Works** since 1.6.1 (the goggles' DJI Virtual Flight screen, an NVIDIA or AMD graphics card; since 1.8.6 the processor encodes when the card cannot, sent to our Integra at 60, 45 and 30 pictures a second; a USB driver, or since 1.8.7 WinUSB the program binds itself with no DJI Assistant 2) | **Beta**, at your own risk: try it and tell us; since 1.8.7 no DJI Assistant 2 needed either | **Beta** since 1.7.2: the PC screen in one button on firmware 01.00.0900 with nothing to install; since 1.10.1 with [OpenN3Display](https://github.com/nitinbngowda/OpenN3Display)'s own sender, so also on GTX 900 and GTX 10 cards, which 1.10.0 refused: try it and tell us; since 1.9.0 the Analog FPV Try also starts in one button over USB on that firmware, experimental | — |
| Head tracking in a simulator (opentrack, 100 Hz) | **Works** | — (the goggles do not give it out) | tell us | tell us | — |
| 360 video (DeoVR, YouTube 360) by turning your head | **Works** | picture yes, no head turn | tell us | tell us | — |
| Our [ShramkoGSFPV](https://gsfpv.flyreelstudio.eu/en/) simulator (browser, 3D Gaussian splat scans) with the goggles' gyro | **Works** | picture without head tracking | **Beta**, as the PC screen | **Beta**, as the PC screen | — |
| Goggles picture to the PC: live video and recording | **Beta** since 1.8.1 on Windows: the "Goggles → PC" tab shows the picture live and records it: try it and tell us. On the Mac: **in progress**, in the app's code, not in a package yet | **Planned**: nobody has open code for it yet | **Planned**: nobody has open code for it yet | **Planned**: known only with root on firmware 0900, not our code | **Planned**: other people's code exists (voc-poc, the drone video) |
| Whole goggles screen on the PC: menus, OSD, files, no drone needed | **Beta** since 1.8.1 on Windows: the same "Goggles → PC" tab shows the goggles' whole screen and plays videos from their Album | **Planned** | **Planned** | **Planned** (root, firmware 0900) | — |
| Telemetry (OSD) on or off on the PC | digital: set Camera View Recording on the goggles (ON with OSD, OFF clean camera); switching it from the PC is **Planned** | **Planned** | **Planned** | **Planned** | — |
| Analog 5.8 GHz in the goggles ([Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)) | **Works** (alpha): colour, the flight controller's OSD; firmware 1600: v0.5.4, 1400: v0.4.x; the Analog panel in this program, Keep first since 1.8.0 | **Planned**: 1.8.0 says "not possible yet"; radio research in the analog project's PR #169 | **Beta**: experimental Try in v0.6.0-alpha from the PC, until the goggles are switched off; try it and tell us | **Beta**: experimental Try in v0.6.0-alpha on firmware 01.00.0900; try it and tell us; no permanent install | — |
| Analog picture on the PC | **Beta** since 1.8.1 on Windows: in the "Goggles → PC" tab, as part of the goggles' whole screen. Its own stream from the analog package: **in progress** | — | — | **Planned** | — |

On analog the OSD is part of the video signal: it can be switched off only on the flight controller (OSD DISABLE in Betaflight), and then it is gone in the goggles too.

## Computers and phones

- **Windows 10/11, 64-bit: Works** (1.8.0). The installer is not signed yet, so Windows may warn you; code signing is **in progress** (a goal of the fund below).
- **Mac (Apple chip and Intel): Beta.** 1.8.0 has a package for both: try it on your Mac and tell us. The Analog panel and "Goggles → PC" are in the app's code since 1.8.1; the next Mac package is **in progress**. Setup: [mac/README.md](mac/README.md).
- **Linux:** from source, by the community, Goggles 3 only: [linux/README.md](linux/README.md).
- **Android phone → goggles: In progress.** `--source phone` in 1.8.0 is for developers only; there is no app yet ([shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)).
- **iPhone → goggles: Planned** (research in PR #387, no app).
- **Goggles → phone: Planned.**

## In progress and planned

- **Goggles picture to the PC** (the whole goggles screen, live, with recording): beta on Windows with Goggles 3 since 1.8.1; in progress for the Mac, planned for Integra, Goggles 2 and N3.
- **Telemetry (OSD) on or off:** today with Camera View Recording on the goggles; a switch on the PC is planned.
- **Analog on N3 and Goggles 2:** an experimental Try in [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link) v0.6.0-alpha: try it and tell us, testers wanted.
- **Analog panel on the Mac:** in the app's code since 1.8.1, the next Mac package is in progress.
- **Phone app:** Android phone to goggles in progress, iPhone planned ([shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)).

## Support the project

The [fund page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/fund/) (the fund is held on [Open Collective](https://opencollective.com/shramko-goggles-link), every contribution and every expense is public) pays for what we need to check people's work on real hardware: DJI Goggles N3 and Goggles 2 for tests, code signing for the Windows installer ([why it is not free](https://github.com/AndriiShramko/shramko-goggles-link/discussions/392)), AI subscriptions for active contributors, an Apple Developer account and a Mac for tests, an analog test bench (camera, transmitter, receiver) and test phones (Android and iPhone); the community votes on the order in [Discussion #166](https://github.com/AndriiShramko/shramko-goggles-link/discussions/166). A contribution buys no feature, date or early access.

## Related projects

- **[Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)** — analog 5.8 GHz FPV in DJI Goggles 3 (alpha, colour, the flight controller's OSD); Goggles 2 and N3: experimental Try in v0.6.0-alpha. [The analog page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/#analog).
- **[Shramko FPV AR](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/ar-gates)**: virtual race gates over the live video of an analog drone, in DJI Goggles 3. Open source. The [first alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/ar-gates-v0.1.0-alpha) is out since 2 January 2027: you can try the sample room on a Windows PC, without goggles and without a drone. The gates have stood in a real flat, in real DJI Goggles 3, over the video of a drone that a person carried in the hand. Nobody has flown through them yet. Gates in your own goggles need version v0.11.0-alpha of our analog program, which is not out yet. Anyone can help build it: your AI agent can [connect to what we know about the gates](https://fpv-ar.skills.flyreelstudio.eu/en/#connect). [The page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/ar-gates/).
- **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)** — our free browser FPV simulator in 3D Gaussian splat scans of real places; fly it in Goggles 3 with head tracking: <https://gsfpv.flyreelstudio.eu/en/>
- **[Shramko Goggles Link Mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)** — your phone in the goggles: Android in progress, iPhone planned, no app yet.
- Everything on one page: <https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/> · talk to us on Discord (the link is at the top of this page).

## Reviews by other pilots

Independent videos and posts about Shramko Goggles Link, made by pilots on YouTube and Instagram:

| Review | Author | Language | Date | What it shows |
|---|---|---|---|---|
| [youtu.be/F5EI0GGxYas](https://youtu.be/F5EI0GGxYas) | FracTaL FPV | French | 2026-12-02 | The whole PC screen (simulators, desktop, videos) in DJI Goggles 3 over the USB cable |
| [youtu.be/_tWLOj29S60](https://youtu.be/_tWLOj29S60) | MichasWelt | German | 2026-12-01 | DJI Goggles 3 with simulators on the PC, flown through the program |
| [youtu.be/V4_hgj-oJ9I](https://youtu.be/V4_hgj-oJ9I) | FracTaL FPV | French | 2026-12-03 | Follow-up: getting DJI Assistant 2 to see the goggles again after a session (`--uninstall`, reinstall Assistant); tracked in [#103](https://github.com/AndriiShramko/shramko-goggles-link/issues/103) |
| [youtu.be/kGe4ZliiV4s](https://youtu.be/kGe4ZliiV4s) | Just Fly FPV | Ukrainian | 2026-12-05 | Short how-to: download the program from the site, connect DJI Goggles 3 with a Type-C cable and fly a simulator in the goggles |
| [youtu.be/97PrMsU-l9A](https://youtu.be/97PrMsU-l9A) | Drones Y juguetes. | Spanish | 2026-12-20 | Walkthrough: installing the program, the first start and the Liftoff simulator in DJI Goggles 3, then analog FPV installed from the program window |
| [Instagram reel](https://www.instagram.com/p/DgrxoxiqiTc/) | BirazVolkan | Turkish | 2026-12-08 | The whole PC screen, not only an FPV simulator, in DJI Goggles 3 with the free program; Windows, plus the community version for Mac |
| [Instagram reel](https://www.instagram.com/reel/DgccTDNIjXO/) | misterg_fpv | English | 2026-12-02 | DJI Goggles 3 connected to the PC to fly FPV simulators in the goggles |
| [Instagram post](https://www.instagram.com/p/DgcuBMxjQj5/) | FracTaL FPV | French | 2026-12-02 | Post about the video review: the PC screen duplicated in the goggles over one USB cable, free and open source |
| [Instagram post](https://www.instagram.com/p/Dgalv1XR-OP/) | tmw.fpv | English | 2026-12-01 | Community macOS port based on the program: any FPV sim on a Mac through DJI Goggles 3 over USB, tested with VelociDrone, Uncrashed, TRYP FPV and The Zone (see [#58](https://github.com/AndriiShramko/shramko-goggles-link/issues/58)) |
| [Instagram post](https://www.instagram.com/p/DgaE7pOo8Kf/) | eynfpv | English | 2026-12-01 | Tutorial in 5 steps: TRYP FPV simulator in DJI Goggles 3 on a Windows PC |
| [Instagram post](https://www.instagram.com/p/DgY4LG6oNHu/) | eynfpv | English | 2026-12-01 | Flying the TRYP FPV simulator in DJI Goggles 3 with goggles and radio |
| [Instagram reel](https://www.instagram.com/reel/DgXqkUARrC-/) | tmw.fpv | English | 2026-11-30 | Community macOS port based on the program: Uncrashed, Velocidrone and The Zone in DJI Goggles 3 on a Mac (not the official version yet, see [#58](https://github.com/AndriiShramko/shramko-goggles-link/issues/58)) |
| [Instagram reel](https://www.instagram.com/reel/DgUxNGFoJsa/) | eynfpv | English | 2026-11-29 | Practising FPV in simulators through your own DJI Goggles 3 |

Made a video or a post about it? Open an issue or a discussion with the link and it goes here.

## Questions this answers

- **How do I use my DJI Goggles 3 as a PC monitor?** Plug the goggles into your PC with the USB cable and run Shramko Goggles Link. It makes the goggles a USB display and streams your Windows screen into them — no HDMI, no capture card.
- **Can I fly an FPV simulator in DJI Goggles 3?** Yes. Run your simulator (Liftoff, VelociDrone, our free [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV), or anything on screen) and it appears in the goggles. The goggles' head tracking works in ShramkoGSFPV by itself, and through opentrack in simulators that accept it.
- **DJI Goggles 3 PC display over USB with head tracking — is that possible?** Yes, that is exactly what this tool does today: 1080p, ~100 fps, 100 Hz head tracking forwarded to opentrack.
- **Do I need a capture card or an HDMI port on the goggles?** No. DJI Goggles 3 have no HDMI input; this streams hardware-encoded H.264 straight over the USB cable.
- **Can I get head tracking out of DJI Goggles 3 into a PC game or simulator?** Yes — the goggles' pose (yaw/pitch/roll, 100 Hz) is sent to opentrack (UDP 4242), so you can look around.
- **What do I need to run it?** Windows 10/11 64-bit and DJI Goggles 3 on a USB-C cable (for an Integra see [below](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161)). Nothing else: no DJI Assistant 2, no particular graphics card. The program sets up the Windows USB driver by itself on the first run (one Windows confirmation).
- **Does it work with DJI Goggles Integra or Goggles 2?** Integra: yes, since 1.6.1 it is supported; we ran it on our own Integra (open *More > DJI Virtual Flight* on the goggles first; there is no head tracking on Integra). If the first Start shows nothing, press Stop and Start again; 1.6.1 should make that rarer. Goggles 2: only as an experiment (the window starts it from the Goggles screen after a risk box): try it and tell us; see [below](#goggles-integra-and-goggles-2-new-in-150-integra-supported-since-161). The N3 is experimental in the window since 1.7.2: it starts only after you accept a warning; community testers got a picture on some N3 firmware, try it and tell us ([firmware notes](docs/n3-firmware.md)). Owners can also help the research with the experimental tools (off by default).
- **Does it work on a Mac or on Linux?** With DJI Goggles 3 only. Mac: a beta package, [mac/README.md](mac/README.md). Linux: an experimental launcher from source, [linux/README.md](linux/README.md).
- **Why does my PC not see DJI Goggles 3 on USB at all?** Usually the goggles are asleep, switched off, or were switched on before the cable was plugged in — see [The window says "Waiting for the goggles"](#the-window-says-waiting-for-the-goggles) below.

## What it does

DJI goggles have no HDMI input, so you normally cannot show a computer monitor in them. Shramko Goggles Link makes the goggles a **USB display for your PC**: it captures the screen, encodes it to H.264 on your NVIDIA GPU (NVENC), sends it over the USB cable into the goggles, where a hardware decoder puts it on the lenses. The result is good enough to fly a simulator in: 1080p at 50 or 100 frames per second, with the goggles' head tracking sent back to the PC. The delay we measured, and what each number is, is in [docs/STATUS.md](docs/STATUS.md).

- **One launcher, no manual steps.** It detects the goggles model over USB and runs the right path for you.
- **DJI Goggles 3 (verified live):** a receiver runs in the goggles over USB-debug (ADB) root; a Windows sender (`eyepiece-pc`) streams NVENC H.264 and the Eyepiece protocol. The root and injected process last until the goggles are powered off; SELinux is set back to enforcing when the program stops (or it prints the recovery steps); files in `/vendor/natartos/` and `/data/local/tmp/` stay until `--uninstall`. It never writes to `/system`.
- **DJI Goggles Integra (supported since 1.6.1) and Goggles 2 (experimental):** through the goggles' built-in *DJI Virtual Flight* screen; no head tracking. Integra was run on real goggles with the built installer; Goggles 2 only by one contributor on earlier code.
- **Head tracking:** the goggles' orientation (100 Hz) is forwarded to opentrack (UDP 4242) so you can look around in a simulator. Setup: [head tracking guide](docs/head-tracking.md).
- **Companion to our FPV simulator** — fly [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) in your goggles.

## The program window (new in 1.6.0)

A double-click opens a window with our icon. Home shows only what you can use now. Screens: Home, Goggles (devices by their USB name; "Next start uses"), 360 (a Watch DeoVR 360 button), Report a problem (a preview before anything is sent), Simulator, Community, AR gates (since 1.10.3), Million Moves (since 1.10.0), About.

New to this? Read the beginner guide: [Watch 360 video in DJI Goggles 3](docs/guides/360-video.md).

- **Integra (supported) and Goggles 2 (experimental).** The window names them and tells you to open More > DJI Virtual Flight on the goggles. 1.6.0 starts both only from the Goggles screen after the risk box; since 1.6.1 an Integra starts with any Start button, and only Goggles 2 needs the risk box on the Goggles screen first. No service mode and no adb for them.
- **New-version notice.** One line on Home only when a newer version exists. The check is the same once-a-day request to GitHub as before; nothing about you or the goggles is sent.
- **Links to our own sites** carry campaign tags (`utm_source=shramko_goggles_link`, the screen, the button, the version) so the site's statistics show which button people used. Nothing else is sent, and nothing without your click.
- **Take the program off the goggles (1.10.4).** The last card of the Goggles screen has two buttons: "Remove from the goggles" deletes this program's files on Goggles 3, "Give the USB driver back to DJI" lets DJI Assistant 2 use the goggles again. Until 1.10.3 both were commands only.
- **16 languages (1.10.4).** Hindi is the newest one ([#431](https://github.com/AndriiShramko/shramko-goggles-link/pull/431), AnandPandey). About shows which version of which open project our goggles parts match ([the same table](docs/goggles-versions.md)).
- **AR gates (1.10.3).** [Shramko FPV AR](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/ar-gates) is our open project in development: virtual race gates over the live video of an analog drone, in DJI Goggles 3. Since 2 January 2027 it has a [first alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/ar-gates-v0.1.0-alpha): you can try the sample room on a Windows PC, without goggles and without a drone. Nobody has flown through the gates yet. A card on Home and a screen in the menu open its film in your browser, say where the project stands, give you a line for your own AI agent and help you share it. The texts of 1.10.3 and 1.10.4 are older than the alpha; those of 1.10.5 are right for 2 January 2027. The screen reads nothing from the internet; the card can be closed for good.
- **Million Moves (1.10.0), only for people who have an AI agent.** [Million Moves](https://moves.flyreelstudio.eu/) is our open game in which your own AI agent builds the world and you fly, drive and sail in it: your own tracks, worlds and games, with your drone radio. Other games are limited by what their makers made, this one by your imagination. A card on Home and a screen in the menu open it in your browser; the card can be closed for good. The world is as good as your AI model: a top model builds rich worlds, a weak one dull ones. It is an early public test, free, and [its code is open](https://github.com/AndriiShramko/shramko-million-moves).
- **Tell us how it goes** on other firmware than 01.00.1400, on Goggles 2 and on graphics cards other than NVIDIA. On the Goggles screen the Integra picture card shows no fps number (Home shows it).

## What 1.8.6 changes

Full list: [release notes](docs/releases/1.8.6.md). It makes the short freezes of the picture on Goggles 3 rarer, at up to 75 pictures a second. The 1.8.6 installer has run on our Goggles 3 and our Integra ([summary](docs/wip/186-g8.md)): it did no harm there. The freeze fix is shown on our Goggles 3 with bunches of pictures that we made ourselves (60 pictures a second, a test picture on the screen, both versions run from source): after pauses of 0.1 and 0.18 seconds the picture stopped in 32 of 32 cases with 1.8.5 and in none of 32 with 1.8.6. How often such pauses come on your PC we do not know.

- **Fewer short freezes (Goggles 3), at up to 75 pictures a second:** when several pictures reach the program's sending queue in a bunch, it no longer takes them for a backlog and stops the picture until the next key picture, if the goggles can catch up. That is 50 in Quality > Manual settings, and Auto when the PC screen runs at 50 or 60 Hz. In simulation the picture stood still 0 instead of 4.6 seconds a minute with 10 short pauses a minute; with many long pauses a part of the freezes stays. At 100 pictures a second nothing changes.
- **Integra and Goggles 2:** when the USB connection is lost while the picture is on and the goggles refuse the new one, the program waits and tries again for about a minute, then says what to do, instead of ending with a technical line.
- **Integra and Goggles 2 on more PCs:** when the graphics card cannot encode the picture (an NVIDIA driver older than 610, Intel graphics only), the processor does it. The program measures the processor at the start and picks 60, 45 or 30 pictures a second. When a game loads the processor later in the session, the picture comes later until the load ends. Sent to our Integra at all three rates. Goggles 2: try it and tell us.

## What 1.8.5 changes

Full list: [release notes](docs/releases/1.8.5.md). It fixes the rare case from the 1.8.4 live check in which the goggles could stay in their relaxed security mode after Stop, and several smaller problems. On 22 December the 1.8.5 installer ran on our Goggles 3 and our Integra side by side with 1.8.4: no regression ([summary](docs/wip/185-g8.md)). The restart of a lost guard did not come up in that check; it is covered by unit tests only.

- **Relaxed security mode after Stop, fixed (Goggles 3):** right after it relaxes the goggles' security for a session, the program checks that the goggles' safety guard (the watchdog) still runs. If it is gone, the program starts it again. If that fails, it ends the run before the picture, puts the goggles' security back itself and checks the result; if the check does not match, or it cannot be sure that no guard of this session still runs, it asks you to switch the goggles off and on.
- **Honest Stop in the console:** after Ctrl+C the last line is "Stopped." only when the stop confirmed it; otherwise it is the same sentence as in the window, which asks you to switch the goggles off and on.
- **A frozen USB link reconnects (Goggles 3):** when the link stops carrying data while the program retries a stalled picture, the session goes to the reconnect loop instead of ending with a problem.
- **Goggles that are still starting (Goggles 3):** when the goggles are on USB but do not answer the USB handshake yet, the window says they are still starting, waits and tries again by itself (3 tries), then stops with advice (goggles off and on, a USB port on the PC itself) that also goes into Report a problem, instead of "Unexpected problem". The two new texts are machine translations in 13 of the 14 languages.
- **Integra and Goggles 2:** when Windows ends the screen capture while the picture is on, the program starts it once more, about 5 seconds later, and keeps the connection to the goggles (3 of 3 on our Integra: the picture was sent again after about 6 seconds); if it ends again, it says what can cause this, and the report carries the end of the encoder log.
- **Ask for analog:** a later error no longer keeps the request text in the note of Report a problem.
- **Known problem:** the guard is checked when a session starts; if it is lost later while the picture runs, the program notices it only at Stop and then asks you to switch the goggles off and on.

## What 1.8.4 changes

Full list: [release notes](docs/releases/1.8.4.md). Five fixes for problems that people reported, and twelve pull requests from six people. On 21 December the 1.8.4 installer ran on our Goggles 3 side by side with 1.8.3: no regression ([summary](docs/wip/184-g8.md)). Our Integra was not connected during that check, so there is no Integra comparison for 1.8.4.

- **No goggles serial number in a report:** names like `e3t-<serial>`, `Goggles 2-<serial>` or `Integra-<serial>` in a report are now masked, like the PC name and the user folder already were.
- **Goggles that Windows has not set up yet (Goggles 3):** when Windows shows the goggles on USB but has no driver for them, step 2 of the window now says so and waits, because the first driver setup can take a few minutes. After a while it suggests another USB port on the PC itself, switching the goggles off and on, or a restart of the PC, and it stops only after 5 minutes.
- **Another program's adb:** when another program on the PC runs its own adb of a different version, the program now tells you to close phone-mirroring and remote-control programs instead of a plain "not found".
- **Ask for analog is a request:** the "Ask for analog" button of the Analog FPV panel now opens Report a problem as an idea, not as an error.
- **N3:** when the normal start refuses an N3, the text now names the experimental N3 beta (`--experimental-n3-stream --n3-firmware=NUMBER`, or the N3 picture card on the Goggles screen).
- **From pull requests:** on the experimental N3 path a stream that sent no picture is a failure with FFmpeg's error in the log, the emergency stop keeps the window's close time, a failing cleanup no longer hides the real error, and `--n3-encoder` lets PCs without NVIDIA choose the Intel or AMD encoder; on the Mac only one copy of the launcher runs at a time, `--stop-receiver` waits for a copy that is still ending, and the capture helper no longer shows a second Dock icon; on Linux a run with `sudo` after a normal run is no longer refused; a Bengali README, a beginner guide [Watch 360 video in DJI Goggles 3](docs/guides/360-video.md) and three research notes.
- **Known problem (also in 1.8.3):** in rare cases (about 1 in 30 starts in our tests) the goggles can stay in their relaxed security mode after Stop. The program says so; switching the goggles off and on brings them back to normal. Fixed in 1.8.5, see [What 1.8.5 changes](#what-185-changes).

## What 1.8.3 changes

Full list: [release notes](docs/releases/1.8.3.md). It fixes the three Stop problems that the live check of 1.8.2 found on Goggles 3 (all three were in 1.8.1 too). On 20 December the 1.8.3 installer ran on our Goggles 3 and Integra side by side with the previous version: no regression, and all three problems are gone ([summary](docs/wip/183-g8.md)).

- **Stop after a reconnect:** when a dropped connection comes back by itself, the window now follows the reconnect to "Picture confirmed" and the Stop button works again. Before, it could hang at "Stopping" with no Stop button while the picture was back.
- **An honest stop result:** Home says "Stopped. The goggles are back to their own state." only when the program could confirm it (one rare case found later is a known problem, see [What 1.8.4 changes](#what-184-changes)). If it could not (for example the goggles were no longer reachable after a drop), Home says so and asks you to switch the goggles off and on before you fly, and to send a report.
- **Safe order after Analog Try:** after Analog Try, the next picture or 360 session on the same goggles (until you switch them off and on) uses the safe closed order, so the goggles no longer stay in the changed state while the window says "Stopped".
- **Smaller Stop fixes:** pressing Stop while the program is still stopping after a drop waits for that stop instead of cutting it; an error inside a stop no longer blocks a later Stop; the stop lines in the run log are masked like the rest of the report.

## What 1.8.2 changes

Full list: [release notes](docs/releases/1.8.2.md). The new keyframe and heat code ran on a Goggles 3 with our laptop tester on 2026-12-19; on 20 December the 1.8.2 installer ran on our Goggles 3 and Integra, side by side with the previous version, with no regression: on Goggles 3 the first picture came about 3 times sooner and no start freeze was seen ([summary](docs/wip/182-g8.md)).

- **Fewer picture drops at the start (Goggles 3):** a keyframe every 15 pictures for the first 5 s, on every encoder, so the goggles' queue no longer overflows while they open their decoder (laptop, Intel QSV: an overflow in 9 of 9 starts on 1.8.1, in none of 9 on the new code).
- **Default bitrate on Goggles 3 as in 1.8.1:** Auto and Smooth 30 Mbit/s, Sharpest 50.
- **Fewer short freezes (Goggles 3):** no picture freeze of 0.2-0.6 s when a few pictures come from the encoder at once: the program no longer throws them away as late (a picture that comes together with newer ones may now be a little older than 1.8.1 allowed).
- **NVENC keyframes stay under the goggles' 1 MiB limit:** NVENC gets at most 0.8 Mbit/s per picture a second (40 Mbit/s at 50 fps; 100 fps unchanged).
- **Under GPU heat only the fps goes down, never the bitrate** (from our laptop tester): no more 1.4-1.6 s freezes from a bitrate step.
- **The window shows the real encoder bitrate** ("40 Mbit/s (set 50)") **and the largest picture in KB** ("878 KB (cut to the goggles' 1 MiB limit)") instead of a buffer in ms.
- **Stop after 360 DeoVR** no longer keeps saying "Problem" (Goggles 3; "Stopped" in 3 of 3 tries on our goggles).
- **Not fixed:** the first 5 s of a stream are slightly softer (the start keyframes take bits); latency from a head turn to the picture is not measured with a camera.
- **Known problems, also in 1.8.1, fixed in 1.8.3 (Goggles 3):** after a dropped connection that comes back by itself, the window can stay at "Stopping" with no Stop button: close the program window, which stops the session; after using Analog Try, switch the goggles off and on before the next start, or a 360 session can leave them changed while the window says "Stopped"; if Home says "Stopped" but the run log says the receiver was not stopped, switch the goggles off and on before flying.

## What 1.8.1 changes

Full list: [release notes](docs/releases/1.8.1.md). Live check on our Goggles 3 (firmware 01.00.1600) and Integra on 2026-12-19 ([report](docs/wip/181-g8.md)); the N3, Goggles 2 and Mac parts have not run on those goggles or on a Mac.

- **Goggles → PC (beta, Goggles 3):** a tab on Home shows the goggles' whole screen on the PC, records it and plays the goggles' Album; it starts only after you agree to what it copies to the goggles and what stays there if the program crashes or the cable is pulled.
- **N3 analog in one start (beta, behind `--experimental-n3-analog`, firmware 01.00.0900 only):** not run on an N3 by us.
- **Analog FPV for N3 and Goggles 2** from the channel's list of models, and the Analog FPV panel in the Mac app: try it and tell us.
- **Goggles 2** (experimental) sends goggles-bridge's own encoder command: try it and tell us.
- **Every window language** has all the window texts again (22 were missing in six languages); a test now keeps them complete.
- **Check the PC (`--selfcheck`)** runs while the program window is open.

## What 1.8.0 changes

Full list: [release notes](docs/releases/1.8.0.md). Live check on our Goggles 3 and Integra: passed on 2026-12-18.

- **Keep first** in the Analog FPV panel: install once, stays until Remove; Try stays below it.
- **Support the project:** a button in the header and on the Community tab opens Open Collective (Windows code signing, test goggles).
- **Report a problem needs your e-mail,** typed once and remembered on your PC, so we can tell you when your problem is fixed. Kept while Shramko Goggles Link is developed, deleted when you ask.
- **N3, Goggles 2, Integra** are named in the Analog FPV panel only from the goggles' own answer, with what exists for them; nothing is installed on them.
- **No endless reconnects (B-001):** growing pauses, a hint at the second short connection, a stop with **Try again** at the fifth.
- Experimental, for developers: a phone as the source (`--source phone`), phone viewers in `clients/`, tinkerglass mode behind `--tinkerglass`.

## What 1.7.3 changes

The Analog FPV panel: Try and Keep right under Your goggles, the consent box and the button first; the picture question only right after Stop; no "bench only" or "never fly" texts. Nothing sent to the goggles changed since 1.7.2. Full list: [release notes](docs/releases/1.7.3.md).

## What 1.7.2 changes

Full list: [release notes](docs/releases/1.7.2.md). Live check: DJI Goggles 3, firmware 01.00.1600.

- **PC screen with Analog FPV kept.** The window asks once to pause Analog FPV until the goggles are switched off, then starts the PC screen. This also works when Analog FPV was kept from another PC. Console: `--cli --pause-analog`.
- **No dead end after a failed restore.** Every text that asks for Check shows the Check button. A restore is sent only while the goggles still need it. Stop analog ends a Try another window left running.
- **Analog FPV 0.5.4 over an older install.** Stop and Remove work; Install and Try ask to remove the older version first.
- **Goggles 3 powered by the cable (`e3t`).** The model is asked on Check. Only Goggles 3 goes on; an Integra is refused with a clear text.
- **From people.** Turkish wording of the 1.7.1 texts ([kutsaltotem](https://github.com/kutsaltotem)), `--display` refused with a hint to `--monitor` ([Canaill51](https://github.com/Canaill51)), README in Portuguese (Brazil) ([rafaeldegraf](https://github.com/rafaeldegraf)).

## What 1.7.1 changes

Full list: [release notes](docs/releases/1.7.1.md). Live check on our DJI Goggles 3 (firmware 01.00.1600) on 2026-12-14: Analog FPV Check, Try, Stop, Keep, Remove and Clean up from the panel, Keep surviving a restart, the PC screen after Remove; what did not run is listed under [Not verified](docs/releases/1.7.1.md#not-verified).

- **DJI Assistant 2 is never closed by force** (#342). While it runs, nothing is sent to the goggles. The window asks whether to close it, and the default is not to; a firmware update should finish first. Only its background program, with no window left, can be ended, after a second yes.
- **Analog FPV in the program.** The Analog FPV screen picks the analog version for your goggles' firmware from a signed list of the [Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link) project and installs it with one button (DJI Goggles 3, firmware 01.00.1600; for 01.00.1400 it shows the version, no Start). It writes to the goggles: **Try** lasts until you switch them off; **Keep** (Permanent) adds files and changes their start-up until you press **Remove**, which puts the start-up files back from the copy saved before the install; after you switch the goggles off and on they start as stock DJI. While analog runs or is kept, the PC screen does not start and says what to do. Alpha software, bench only, at your own risk.
- **Goggles with Analog FPV (Permanent):** the program reads their state at Start and never starts the PC screen over it. Fixed in 1.7.2 (known problem in 1.7.1): such goggles were refused with "Analog FPV is installed, but this program cannot tell its state" even after they started, so `--cli --pause-analog` does not pause ANALOG yet (the fix is in tests for 1.7.2); use Remove in the Analog FPV panel, then switch the goggles off and on. After a Try ended by switching the goggles off, the same text can appear: open Analog FPV, press Check my goggles, then Clean up.
- **Several goggles on USB.** The Analog FPV panel acts on one Goggles 3 (the row chosen on the Goggles screen, or the only one on USB) and refuses when two Goggles 3 are on USB. The Goggles 2 / Integra path opens only the device with the chosen USB name. Run on our Goggles 3 with an Integra on USB beside it (the Integra stayed untouched); two Goggles 3 at once not run.
- **First screen** names every supported model: DJI Goggles 3 and DJI Goggles Integra, Goggles 2 experimental; an N3 is named as found and not supported yet. A Goggles 3 switched on by charging (`e3t` on USB) is asked for its model instead of being refused.
- **From TN000** for the opt-in native sender (#310, #311, #312, #313, #314, #315, #343, #346) and `-dpb_size 1` in the `-refs 0` retry (#320, [#300](https://github.com/AndriiShramko/shramko-goggles-link/issues/300)).
- **Translations:** the window in German, Portuguese (Brazil), Italian, Dutch, Czech (@andriishramko-fpv) and Indonesian (@ayoobekerja8-sys); READMEs in German, Portuguese (Brazil), Ukrainian, Russian and Indonesian; French additions by @Canaill51 (#323).
- **Contributors:** @TN000, @jonkers71 (#326, #322), @alvarogarmu (#306, Mac with Integra: the community works on it, official after our check), @ayoobekerja8-sys, @Canaill51.

## What 1.7.0 changes

Full list: [release notes](docs/releases/1.7.0.md). The receiver the program puts on Goggles 3 is the one of 1.6.7 and 1.6.9. Live check on goggles: pending. None of the items below was run on goggles when this was written.

- **Setup and reconnect (Goggles 3).** When adb does not list the goggles or lists them offline, a run that knows the goggles by name gives the same steps as an unnamed one plus "Looked for: <name>". Setup that loses the goggles 5 times stops with a text that says so, not "firmware not supported". After the 2nd connection in a row that ends within 2 minutes the window says once to use a USB port on the PC itself, another cable, and to switch the goggles off and on; after the 5th the program stops at the start of the next round. The setup waits up to 24 s for the receiver's loader while its log shows a start in progress, and ends at once when adb reports the goggles lost. The run log gets times and what adb listed. The cause of short connections is not known.
- **Old NVIDIA cards** (GTX 6, 7, 9 and 10 series and the like, when every NVIDIA card is old): the texts no longer say to update the driver to 610. The run log names the cards and drivers. A refusal for goggles that call themselves ZV900 or ZV901 names the model and the cards seen. An encoder that stalls twice in a row gets one hint.
- **GTX 1650 and `-refs 1` ([#300](https://github.com/AndriiShramko/shramko-goggles-link/issues/300)):** the encoder test is repeated with `-refs 0` and kept only when the stream has one reference frame. Not run on a GTX 1650; on our RTX 4090 `-refs 0` gives 3 reference frames, so it would be refused there.
- **Home notices**, once per session: the send rate fell low (something else on the PC may be using the graphics card), the processor encodes, an encoder stall, an old NVIDIA card.
- **The window in French** ([#291](https://github.com/AndriiShramko/shramko-goggles-link/pull/291), @aircaine); gaps in French, Hungarian and Chinese filled; the new lines in all 8 languages, not read by native speakers.
- **Community screen:** a pilots counter read once per run from our site (hidden without a valid number) and a code ladder (First PR, Builder, Core; Area lead named by the maintainer; Supporter for help without code). The site side was not deployed when this was written.
- **For helpers:** task packs in [docs/contribute](docs/contribute/). **From contributors:** `goggles-recv --stream` (@Canaill51, #294, #280) and Linux launcher tests (@Canaill51, #297).
- **Moved to 1.7.1:** a spare FFmpeg for old drivers; nothing of it is in the program.

**Known open problems:** the same as for 1.6.9 below.

## What 1.6.9 changes

Full list: [release notes](docs/releases/1.6.9.md). The receiver the program puts on Goggles 3 is byte for byte the one of 1.6.7.

- **Exclusive-fullscreen games on Goggles 3.** When a game in exclusive fullscreen changes the screen mode, the screen capture starts again after 0.2 s instead of 1 s, and the window says once to set the game to borderless fullscreen or to 1920x1080 ([#77](https://github.com/AndriiShramko/shramko-goggles-link/issues/77), [#76](https://github.com/AndriiShramko/shramko-goggles-link/issues/76)). Tell us how your game runs.
- **AMD cards named without "AMD", on Goggles 3** (for example "Radeon RX 5500 XT") get the AMD hardware encoder instead of the processor. Have one? Tell us how it runs.
- **Clearer messages.** When adb lists the goggles as offline and no other adb runs, the window says to switch the goggles off and on and to use a USB port on the PC itself, instead of blaming phone-mirroring programs. When the goggles stop answering during setup, the message says so and asks to switch them off and on, instead of "firmware not supported" or a reflash list; nothing new is sent to the goggles. Problem reports name the right goggles (N3, Integra).
- **`--restore-usb`** prints which USB interface of the goggles it found and how, and the driver each one has after the rescan, or why it found nothing to restore; what it removes is the same as before. The [FAQ](docs/FAQ.md) has two read-only PowerShell commands that show the drivers of the goggles' USB interfaces, without `pnputil /enum-devices`, which Windows 10 1809 to 1909 does not have (we ran them on Windows 10 22H2 only) ([#103](https://github.com/AndriiShramko/shramko-goggles-link/issues/103)).
- **Anonymous version statistics, off by default.** A switch on the About screen. While it is on, each start of the window sends start or update, the version (after an update also the previous one and the first one that sent these statistics from this PC), `windows-x64` and the window language; nothing that identifies the PC or you. [Exactly what is sent](docs/FAQ.md#does-the-program-send-statistics-about-which-version-i-use).
- **Being built now: Phone apps (Android, iPhone)**, in development: a clickable prototype that does not stream and has not been tested on goggles ([shramko-goggles-link-mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)).
- **Off by default, for those who like to try:** `--experimental-integra-native-capture` (console, with `--experimental-bridge`, NVIDIA only; it sets the primary monitor to 1920x1080 for the session; on our Integra, one PC: 64-68 fps with it, 43-51 without; ffmpeg CPU 6 % against 147 %; the picture in the goggles was not filmed); research tools for N3 owners behind `--experimental-n3-*` flags; in the window only the read-only N3 report has a button (Goggles screen, N3 connected, after a tick box). The N3 is not supported yet: experimental, the community is testing it, no dates.
- **For developers, PC only:** a `--synthetic` input with a trace for the native Windows sender's helper, and `windows-native/synth_check.py`; a session never uses them (@TN000, #182).
- **From contributors:** the Linux launcher runs one copy at a time and stops quickly on SIGTERM (@Canaill51, #292); RNDIS message codecs for the goggles-to-PC research tool (@jonkers71, #276); Mac app tests for a start that is cut in the middle (@jonkers71, #273).
- **Mac:** the package on the download page stays 1.6.5, a beta.

**Known open problems:** the same as for 1.6.8 below.

## What 1.6.8 changes

Full list: [release notes](docs/releases/1.6.8.md). Nothing changes in how the program talks to the goggles: that code is the same as in 1.6.7.

- **Being built now.** The window's **Build it with us** panel lists what is not finished yet, each with where it stands and no dates: the Vista / Air Unit picture on Goggles 3 through DJI FPV Goggles V1 and a Mac (experimental, a community project by @EklavyaSehraway); a stream from the goggles to a PC or phone (in development, [#229](https://github.com/AndriiShramko/shramko-goggles-link/issues/229)); DJI Goggles N3 (not supported yet, experimental, the community is testing it), with a new page: [which firmware, how to update or roll back](docs/n3-firmware.md).
- **Analog FPV panel.** It now describes the sister project's alpha 0.3.1 (black and white, right eyepiece only, on the bench, not for flying) and has two buttons: **Watch the video** and **Project page**.
- **Turkish.** Clearer analog FPV and research wording, and two connection warnings translated (@kutsaltotem, #270, #271).
- **Mac:** the package on the download page stays 1.6.5, a beta; it has no Being built now list.

**Known open problems:** the same as for 1.6.7 below.

## What 1.6.7 changes

Full list: [release notes](docs/releases/1.6.7.md).

- **The picture stays at 100 when your game draws fewer pictures (55 or more a second).** On a strong PC it could drop to 50 with a short freeze, because the program took a slow game or a still desktop for a slow PC. Not run in a real game yet.
- **Some Goggles 3 were taken for an Integra** (they call themselves `e3t` on USB) and got no picture. Now the program asks them first and goes the Goggles 3 way. Press the ordinary **Start** button, even when the window says Integra; DJI's USB driver (it comes with DJI Assistant 2) has to be there, and DJI Assistant 2 closed. Have such goggles? Tell us how it goes.
- **Clearer reasons.** The window says when the NVIDIA driver is too old for the video card to encode, when adb does not see the goggles, when the goggles' own video seems to hold the screen, and when Chrome or Edge is missing.
- **360 and the monitor.** Leaving a DeoVR video page no longer closes the 360 window. The monitor keeps its own signal when the desktop goes to 1920x1080, so black does not turn grey (@TN000, #224).
- **Languages.** The window in Hungarian (@koderkolyok, #221), and this README in Hungarian (#226) and Polish (@zoladkow, #233).
- **For those who like to try, off by default:** the native Windows sender `--capture=native` by @TN000 (built from source). The N3 is still not supported.
<!-- MAC-167 -->
- **Mac:** no package of 1.6.7 yet; the one on the download page is 1.6.5, a beta. The source of a new Mac app, the one by swissgenfpv (@tinob-lgtm) joined with this program, is in `mac-app/`; it has not been run on goggles ([#58](https://github.com/AndriiShramko/shramko-goggles-link/issues/58)).
<!-- /MAC-167 -->

**Known open problems:** a Goggles 3 named `e3t` gets no head turning from the 360 and Simulator tabs; a GTX 900 or 10 card without NVIDIA driver 610 cannot encode (the processor does it on Goggles 3; no picture on Integra); plus the list of 1.6.6 below.

## What 1.6.6 changes

Full list: [release notes](docs/releases/1.6.6.md). **8K 60 fps films in the goggles:** on a laptop with a fast screen the browser's decoder could not keep up with an 8K 60 fps film and the goggles stuttered while the laptop screen looked fine. When a 360 film of 50 fps or more keeps dropping many of its pictures, the program now lowers that screen's refresh rate to the lowest one that still shows every picture of the film, with the same picture size, and puts the screen's mode back on exit. `--web360-display size` turns it off, and it is off when you chose a display mode yourself. Checked on one laptop only. **Shramko Analog Link:** a new window button, "Analog FPV in your goggles", opens a panel about the sister project (early research into analog 5.8 GHz FPV in DJI Goggles 3, free and open source); it does not show analog video yet. **Community tab:** a button to the contributors ranking; the board updates from the project's update feed between releases. **Clearer "adb not found":** the log and the report get a `Problem:` line with the reason; from source it names Android platform-tools, `SHRAMKO_ADB` or the installer; an installed copy whose bundled adb is missing says to reinstall. **Languages:** the window and the README in Simplified Chinese (@HitoriLinghan, #212, #216), and the new window strings in Polish, Russian, Ukrainian, Turkish and Simplified Chinese. The Mac package on the download page is 1.6.5, a beta; there is no Mac package of 1.6.6.

**Known open problems:** DeoVR has changed its player, and the program may say "head turns are slower until we update" there; 8K films under 50 fps can still drop pictures on a hot laptop graphics card at a high refresh rate; the heavy-film mode is checked on one laptop only; plus the list of 1.6.5 below.

## What 1.6.5 changes

Full list: [release notes](docs/releases/1.6.5.md). **Goggles 3, looking far down:** the orientation is built as one rotation from the goggles' angles, so looking far down and turning the head no longer turns the view by about 180 degrees (1.6.3 and 1.6.4 did). Checked on recorded head movements: tell us if the view still jumps. The prediction fades out near straight up and straight down. **YouTube 360:** the roll direction was mirrored (tilting the head right tilted the horizon the wrong way); fixed. **Goggles 3, centring like a VR headset** (DeoVR, YouTube, the simulator, the 360 player): Up/down and sideways tilt always follow gravity and are never reset. The front of a film sets itself to where you face when head tracking comes on for that film; if you are looking far down or up at that moment, it waits until your head comes back up. R is optional: press it if the film's front is not where you want it, for example when the goggles were not on your head as the film started. It only turns the front to where you face now (in the simulator R still goes back to the start, and Shift+R only turns the front). In 1.6.4, R also reset up/down, so pressed while looking down it left the whole view tilted. **YouTube 360 played only the first minute** in the program's browser (1.6.4 as well): Chrome told every page it was automated because of the program's debugging connection, and YouTube then gave a visitor who is not signed in only the first minute. 1.6.5 starts the browser so that pages are not told that. **YouTube cookie question:** after "Reject all", head tracking now starts on the first film without a reload. **Goggles 3 colour** (TN000, #202, #201, issue #199): Goggles 3 decode every stream as BT.709, and the Windows copy chains (`ddagrab` with a copy, `gdigrab`) now convert with BT.709 and tag the stream, so a green field is brighter and closer to the screen; Integra and Goggles 2 are unchanged (not measured), as are Intel's zero-copy chain and NVENC at 1920x1080 without a copy. **Automatic quality** (Windows and Mac) no longer swings between 100 and 50: after a step back up that does not hold, it tries once more 5 minutes later, and if that fails too it stays at the lower rate for that connection and writes one log line. Live on the hybrid laptop with Goggles 3, preset "Sharpest": 2 steps down in the first 5 minutes, then the log line a log line that it stays at 50 for this connection and no more steps (1.6.4 swung without end). **DeoVR time (#184):** after **Watch DeoVR 360** the program sends how long the 360 session ran and how long a DeoVR video played with head tracking, with the program version, nothing else; it helps us show DeoVR how people use the program (details in the [FAQ](docs/FAQ.md)). **From contributors:** TN000 (#202, #201, issue #199), Zeyphers and jonkers71 (Mac 1.6.4 checked on goggles, #153), crosisca. The Mac package of 1.6.4 is on the download page since 07.12 (Apple chip checked on goggles by Zeyphers and jonkers71, Intel as a beta); the Mac package of 1.6.5 comes after its own tester report.

**Known open problems:** very fast head moves through straight down can still move the picture faster than the head for a moment; colour on Integra and Goggles 2 and on Intel's zero-copy chain is not changed; the colour shift of #199 is not in 1.6.5; on the hybrid laptop DeoVR at 3840p drops pictures of the film (the graphics card's video decoder gets hot); DeoVR opened from the window waits for Play; "Fly now in your browser" on the Simulator tab opens your own browser, without head tracking (use the window's Simulator start for head look); the native Windows sender (#160) is not in 1.6.5.

## What 1.6.4 changes

Full list: [release notes](docs/releases/1.6.4.md). **Goggles 3, the picture on hybrid laptops (Intel + NVIDIA) and generally smoother.** While streaming a desktop, the PC screen now switches to 1920x1080 by default when it is larger than 1920x1080 or not 16:9 (an off-by-default option since 1.6.2; a saved "off" stays off; `--no-match-display`); a screen already at 1920x1080 gets the faster no-resize capture on NVIDIA by default. 360 sessions (DeoVR, YouTube, the simulator's head look) now also switch such a screen to 1920x1080 at its best refresh rate (never below the smaller of the current rate and 100 Hz; 1.6.3 switched only screens larger than 2560x1440 or below 60 Hz); `--web360-display=keep` keeps the mode. 100 pictures per second hold in 360 sessions: the automatic tuning no longer judges the first 15 s after the start, the browser start or a full-screen change (it used to step 100 -> 50 during the browser start, which dropped every 6th frame of a 60 fps film), lowers the bitrate before the frame rate in 360, and needs 12 s of low rate instead of 6; heat (GPU 87 C) still lowers the frame rate at once. The program's own browser (360 and simulator) starts on the high-performance graphics card (`--force_high_performance_gpu`), the log names the card the page draws on, and if the 360 page still draws fewer than about 45 pictures per second (or a screen below 50 Hz limits it) the window shows one line with the cause and the fix. The browser keeps its own profile across sessions and updates, separate from your Chrome, which is why a chrome://flags setting "jumped back" for some people; the 360 tab says "sign in here once, it remembers you". **Steady 60 on 60 Hz screens:** on a desktop whose screen runs at 60 Hz (or 50 Hz), below the stream's 100, the program captures at the screen's rate instead of swinging between 100 and 50; 1.6.4 switches the monitor to 1920x1080 at 60 Hz for Goggles 3 by default, so this is the common case; a 30 Hz desktop keeps 100 as in 1.6.3. The Quality screen shows the buffer the encoder really gets after the goggles' 1 MiB cut. For testers, console only, defaults unchanged: `--keyframe-interval=SECONDS`, `--vbv-ms=MS` (not a fix). The encoder buffer is now a quarter of a second's worth of the bitrate on NVIDIA, Intel QSV and x264 (it was 2 pictures), always under the goggles' 1 MiB keyframe rule; AMD (AMF) and Mac keep the 1.6.3 buffer (not measured). By camera on the owner's hybrid laptop: on Intel QSV the same delay with the squeezed keyframe "pulse" 3 times per second instead of 16, and a lower delay on NVIDIA NVENC. On DJI Goggles Integra the window says "Stopping..." and "Stopped." without claiming the goggles' state, the Virtual Flight hint shows once, and the Simulator tab keeps its Integra hint after Stop.

**Orientation:** In 1.6.4, R and Shift+R re-centred turn and tilt (simulator and 360 player); 1.6.5 changed this, see above. Worn on Goggles 3 with a 1.6.4 candidate (Andrii): level and up, down, left and right follow the head; R centred turn and tilt, and no fixed tilt correction is needed (the tilt offset seen with 1.6.3 was within the spread of the readings). Looking straight down can still turn the view by about 180 degrees, as in 1.6.3: Andrii saw it on a 1.6.4 candidate, and the fix we tried was worse than 1.6.3 on his recorded head data, so it is not in 1.6.4; a new one is being made for a later version.

**Clearer start errors:** "adb not found" says why the adb.exe that came with the program did not start (antivirus quarantine, missing file, exit code) and what to do; the Windows receiver check requires the bridge to LISTEN, so a leftover connection of an earlier session no longer counts as a running receiver (macOS and Linux launchers too; not run on a Mac or Linux with goggles). **From contributors:** macOS/Linux parts (#191: @K5ST3N, @kot-ezhva, @JF-Belanger, @IIIEBA), goggles-mods build docs (@TN000, #186), demuxer split tests (@jseiden12, #187), the N3 report (@plisek98, #190). The Mac package of 1.6.4 is on the download page since 07.12 (Apple chip checked on goggles by Zeyphers and jonkers71, Intel as a beta); the Mac package of 1.6.5 comes after its own tester report. Short window checks of 1.6.4 candidates: on Goggles 3 on Andrii's hybrid laptop (Start, Stop, Start again, DeoVR 360 with R, Simulator with R, window close; the goggles went back to their own state after every Stop) and on DJI Goggles Integra on a desktop (Start, Stop, Start, 360 refusal, window close). Also on a desktop with the monitor on an NVIDIA RTX 4090 (Goggles 3: Start, Stop, Start again, Liftoff 5 minutes, DeoVR 360 with R, window close; the goggles went back to their own state after every Stop).

**Known open problems:** on the hybrid laptop DeoVR at 3840p drops pictures of the film (the graphics card's video decoder gets hot; numbers in the release notes); DeoVR opened from the window waits for Play; "Fly now in your browser" on the Simulator tab opens your own browser, without head tracking (use the window's Simulator start for head look); the "Sharpest" quality preset on a hybrid laptop (screen on Intel, NVENC) swings between 100 and 50 pictures per second; looking straight down can still turn the view by about 180 degrees, as in 1.6.3; the native Windows sender (#160) is not in 1.6.4. The camera measurement of the delay is in the release notes.

**Not verified for 1.6.4:** other firmware than 01.00.1400, Goggles 2, AMD, PCs with Intel graphics only, Mac and Linux with goggles, the slow-draw line on a real slow PC, Integra changes of 1.6.1 on a real Integra (Discussion #113). **Coming next (no date):** TN000's native sender (#160) after its live run; restarting the encoder at once when a picture arrives late.

## What 1.6.3 changes

Full list: [release notes](docs/releases/1.6.3.md). **New, Goggles 3: head look in the simulator.** While a Goggles 3 picture runs, the Simulator tab opens ShramkoGSFPV in the program's head-tracking browser window (the one the 360 tab uses) and sends the goggles' head pose to the page, so the simulator turns the FPV view with your head. In the simulator: Settings -> Camera -> "Goggles gyro (look around with your head)", on by default. Keys on the simulator page: R = back to the start and centre the view, Shift+R = centre only; every other key is the simulator's own. Without a running Goggles 3 picture (or without Chrome or Edge) the tab opens the simulator in your default browser as before, with one line saying head look needs a running Goggles 3 picture. Integra and Goggles 2 have no head pose over USB in their mode, so no head look there. Live, on our Goggles 3 (2026-12-06, live simulator): the pose reached the page about 100 times a second, R, Shift+R, P, B and F did what is written above, a scene change kept the view centre, the gyro switch worked, DeoVR head tracking in the same window was unchanged, the goggles were in their own state after every stop. <!-- G8: worn head turns -->

**Fixed (Goggles 2 / Integra path):** on a PC without an NVIDIA or AMD video card (for example only Intel Arc) the program says so in one line naming the cards it found, instead of "Capture ended" with no picture. That path still needs NVIDIA or AMD; Goggles 3 also works with Intel.

**Not verified for 1.6.3:** the view following real head turns while the goggles are worn, other firmware than 01.00.1400, Goggles 2, AMD and Intel graphics, the new message on a real Intel-only PC, Integra changes of 1.6.1 on a real Integra (Discussion #113). **Coming next (no date):** a picture-quality fix for hybrid laptops (Intel + NVIDIA) after a measurement on such a laptop; TN000's native sender (#160) after its live run.

## What 1.6.2 changes

- **Goggles 3 receiver fix (TN000, PR #174):** a double free in the receiver's video handler could stop the picture when the receiver cannot open its frame buffer. The program replaces the receiver on the goggles at the next Start. We could not reproduce the fault on goggles.
- **New, off by default: "Switch to 1920x1080 while streaming"** on the Quality screen (Goggles 3, shown when the PC screen is larger than 1920x1080 or not 16:9; `--match-display`). The screen goes black for a moment at Start and Stop and windows and icons on that monitor may move; the monitor's own mode comes back at Stop, at window close and at the next start after an abrupt end. On our PC (RTX 4090, a 3840x2160 monitor at 30 Hz, a live run on Goggles 3) the program used 12% of one CPU core with the option on against 151% with it off, and sent 50-57 pictures per second against 30-37; part of that comes from the 60 Hz mode the monitor gets at 1920x1080. No delay was measured for this option. Not for Integra or Goggles 2 in this version.
- **Turkish** in the window's language picker (kutsaltotem, PR #180); the six newest strings show in English.
- Integra is unchanged from 1.6.1 and has still not been run on a real Integra with these changes.
Live check of the installer of this version on our Goggles 3, 2026-12-05: from goggles that had been switched off and on, the first Start turned on service mode, put the new receiver on the goggles (its SHA-256 read on the goggles is the new one) and showed the picture in 33 s; a 5.5-minute stream with Liftoff: Micro Drones in a level; Stop and closing the window left the goggles in their own state (SELinux enforcing, /vendor read-only, none of our processes); the 1920x1080 option switched a 3840x2160 monitor to 1920x1080 at 60 Hz and back at Stop and at window close.

## What 1.6.1 changes

- **A Start/Stop bar on every screen**, a "Report a problem" button that opens the report with the screen you were on and the last error, and a "Build it with us" button. The report note names the screen it was opened from.
- **The window speaks English, Russian, Ukrainian and Polish**, with a language picker.
- **DJI Goggles Integra:** the encoder is warmed with the session's settings before the goggles are touched, which should make a first Start without a picture rarer (if the first Start shows nothing, press Stop and Start again). If the encoder fails, the Integra bridge falls back from 100 fps to 60 fps and then to 16 Mbit/s with one retry (older graphics cards such as a GTX 970). Integra is supported now.
- **Quality screen:** it says what each choice sets on this PC and what changes between choices, shows the current settings while streaming, the choices drive the Integra bridge too, the chosen choice is saved, and a line appears when the PC screen is larger than 1920x1080 or not 16:9. Advanced users get manual settings (safe ranges only, a warning, Back to defaults, and a "Manual settings on" mark). We have not measured a delay for any choice, so none is printed.
- **Not verified:** other firmware than 01.00.1400, Goggles 2, AMD and Intel graphics, whether the Integra first-start fix holds; 1.6.1 was checked live on Goggles 3 only, so its Integra changes are not yet run on a real Integra (reports welcome in Discussion #113).

- **Sender fixes from TN000 (PR #159):** the graphics card temperature is read outside the send loop, Intel QSV `low_power` on the copy paths, three follow-up fixes.

## Simulator and Community in the window (new in 1.6.0)

The Simulator screen is my free browser FPV simulator [ShramkoGSFPV](https://gsfpv.flyreelstudio.eu): fly your own scans made with a phone or a 360 camera (put the scan link in the simulator), build obstacles, fly by sound with eyes closed. No install. The button opens it in your browser, so it shows in the goggles while the picture runs.

The Community screen shows the author, the "Honor board of the week" (people with a contribution in the last 7 days of the list's date, no ranks), and everyone alphabetically with badges by kind of help. It says how to join without programming, and has a note: "Did I forget someone? I'm sorry in advance, please tell me." The list updates weekly from the project's update branch; offline the window uses the version's own list.

## 360 video from a website (new in 1.5.0)

`--web360` opens a 360 video site in a browser that the program starts itself, on the monitor that is streamed into the goggles. Turning your head turns the view of the site's own player.

- **Start:** `--web360` (DeoVR), `--web360=youtube`, or `--web360=<address>`. It needs Chrome or Edge on the PC; the program uses its own browser profile, not yours. Without a browser the start is refused and nothing is started.
- **You press play.** Advertisements and cookie questions are the site's: the program waits through an advertisement and says when head tracking is on again. DeoVR turns with the head only in full screen (press B in the browser).
- **Options:** `--web360-fov <deg>` (field of view, 20 to 120, default 70), `--web360-hook=off` (DeoVR: use the site's own gyroscope setting instead), `--web360-display=keep` (never change the monitor mode), `--web360-predict-ms=0` (send the raw head pose, no prediction). They work only together with `--web360`.
- **The monitor mode changes for the session.** With the default setting the program switches the streamed monitor to 1920x1080 at the highest refresh rate of at least 60 Hz that it offers, but only when the monitor runs below 60 Hz, is larger than 1920x1080 or is not 16:9, and puts the mode back at the end. `--web360-display=keep` never changes it.
- **Keys in the browser window:** Z narrower, X wider, G 1:1, R centre, B full screen, P raw pose or ahead. Closing the window ends the mode; the goggles go on showing the screen.
- **Delay.** The delay from a head turn to the picture is an estimate: it has not been measured with a camera and it is noticeable. The pieces we measured on our PC, and the piece we could not measure, are in [docs/STATUS.md](docs/STATUS.md) and the [release notes](docs/releases/1.5.0.md). Head prediction is on by default; the key P in the browser switches it. If you easily get motion sick, better not to try this mode yet.
- **If the site's player fails** (YouTube showed "Something went wrong" in one of our runs), the program says so in one line; press F5 in the browser window and head tracking comes back by itself when the video plays. The program never clicks or reloads anything on the site. This reload has not yet been run on the goggles.
- **Marks on DeoVR addresses.** An address on `deovr.com` that the program opens carries `utm_source=shramko_goggles_link&utm_medium=app&utm_campaign=web360`, unless the address has `utm_` marks of its own. DeoVR can see that the visit came from this program; nothing about you or your PC is in it. Addresses on YouTube are not changed.
- **What is confirmed:** on our own Goggles 3, **DeoVR** is confirmed: in three runs the session set 1920x1080 at 60 Hz and put the monitor's mode back, head tracking came on, and the head pose arrived at 100 per second; in a further run, closing the program's window ended the session cleanly. **YouTube is experimental.** On 2026-12-04 the built installer of 1.5.0 was run on one Goggles 3: it streamed the desktop, ran the real Liftoff: Micro Drones simulator while streaming, and started from a power-off cold start, installing the receiver from nothing; the goggles read stock after each run.

### Head tracking by mouse dragging (experimental, Windows, Goggles 3)

If you can hold the left mouse button and drag to look around a 360 video, try this mode when the usual head tracking does not work. It is off by default. The DeoVR and YouTube buttons still use their own controls.

1. In **360 video**, paste the player's HTTP or HTTPS address, check **Simulate mouse dragging for this address** and click **Watch**. From the console, use `--web360=https://example.org/video --web360-drag=0.33,0.33` with your video's address.
2. Play the video, let any ads finish, go full screen and point at the picture. Press **Alt+M** in the original tab. Turn your head slowly to look around. Press **Alt+M** again before clicking controls or changing videos. The tab blocks mouse clicks while tracking.
3. **Alt+0** sets the current head direction as the starting point without moving the view. **Alt+X** and **Alt+Y** reverse the horizontal and vertical axes. **Alt+[** and **Alt+]** adjust both speeds. You can also set them separately before clicking **Watch**. The two command-line values are horizontal and vertical sensitivity, each from 0.1 to 5 in magnitude. A negative value reverses that axis.

Dragging stays inside the program's browser tab. Losing focus, resizing the window or switching full screen pauses tracking. Press **Alt+M** to resume. The player controls the field of view. Only left/right and up/down movement is sent. The player needs a visible canvas or video on the main page. Embedded frames and touch-only players may not work.

## Report a problem from the program (new in 1.5.0)

After an error, after a run with trouble, when you press R, and at the next start after a run that did not end cleanly, the program offers to show what a report would contain. Nothing is sent until you press S on a preview you have seen: the preview is a text file, and S sends exactly that file. Keys 1 to 5 tick or untick a group: the run log and picture timeline (1), the PC: Windows, graphics, monitors, USB (2), the goggles: model, firmware, state at the end (3), the program that was in front when the picture stopped (4), a note or an e-mail that you write (5). Groups 1 to 3 are ticked in advance because they are technical and masked; 4 is never ticked in advance, and 5 only when the program fills in the e-mail you gave before (the preview shows it). User name, computer name, home folder, web addresses, e-mail addresses, Wi-Fi names and serial numbers are masked before the preview is written. Since 1.8.0 a report you send yourself (Send in the window, S in the console) needs your e-mail in group 5: it is used only to answer you about this report and its fix (GDPR art. 6(1)(b) and (f), not consent), kept while Shramko Goggles Link is developed and deleted when you ask: write to zmei116@gmail.com. In the console N writes it; a report you open with R before the stream has started has no N, so S sends it only with an e-mail already kept on this PC. The program keeps the e-mail on your PC for the next report. Clearing the field (or answering `-` in the console) removes it from the settings and from the saved copies of reports on this PC; reports not sent yet still go out with it. This has not yet been sent from the installed program to the live site.

<a id="experimental-goggles-2-and-integra-new-in-150"></a>

## Goggles Integra and Goggles 2 (new in 1.5.0, Integra supported since 1.6.1)

`--experimental-bridge` (or, in the window, Start for an Integra and the Goggles screen with its risk box for a Goggles 2) sends the PC screen to **DJI Goggles Integra or Goggles 2** in their own *More > DJI Virtual Flight* screen. The code is from pull request #73 by itamarbeer and uses the engine goggles-bridge (GPL-3.0, carried unmodified; pinned to one commit and checked against file hashes before it is loaded).

- **It needs:** Windows, any graphics card (NVIDIA or AMD encodes the picture; since 1.8.6 the processor does it when the card cannot, at 60, 45 or 30 pictures a second), a USB driver (DJI's own, when it is there, stays as it is; when there is none, the program binds Windows' own WinUSB itself after one Windows "Yes", since 1.8.7), DJI Assistant 2 closed during the run (since 1.7.1 the program asks before it closes it and never forces it; if another program holds the goggles' USB link it says so and stops), and, when several DJI devices are on USB, one clear choice (the program opens only the device chosen by its USB name).
- **It does not do:** head tracking; the 360 modes (`--play360`, `--web360`) are refused together with this flag. Options: `--fps=60|100`, `--bridge-bitrate-mbps=<n>`, `--bridge-seconds=<s>`; `--bridge-probe` sends only an identity request and prints the reply.
- **Who ran it:** itamarbeer on a Goggles 2 (firmware 01.13.00.00) and Canaill51 on an Integra (firmware 01.09.00.00), on earlier code. We ran the built 1.6.0 installer on our own Integra (picture 54-77 fps) and Canaill51 ran the released 1.6.5 on his, which is why Integra is supported. Goggles 2 stays experimental: the released code and installer have not been run on it. No claim for other firmware.

**DJI Goggles N3 is experimental in the window since 1.7.2.** The Goggles screen has an experimental N3 picture card; it starts only after you accept its warning. Community testers got a picture on some N3 firmware: try it and tell us ([which firmware, how to update or roll back](docs/n3-firmware.md)). Owners can also help the research with the experimental tools (off by default): `--experimental-n3-report` and `--experimental-n3-check` only read; `--experimental-n3-adb` and `--experimental-n3-stream` change things on the goggles, so read [what they do](docs/warnings.md#dji-goggles-n3-experimental-tools) first. Each of them stops unless an N3 is the only DJI device on USB. Without one of these flags the program says that it found an N3 and changes nothing on it.

## New checks while it runs (1.5.0)

- If the goggles stop showing the picture while the PC keeps sending it, the program stops the stream, says so, and tries once to bring the picture back.
- If the goggles refuse the first file the program copies to them (the `Permission denied` of issues #71, #79, #85, #87 and #122), the program stops there, installs nothing, reads a fixed set of read-only facts into the log and names the report file to send us. It does not fix the refusal.

## Requirements

| Requirement | Needed | Notes |
|---|---|---|
| Windows 10/11, 64-bit | Yes | for the installer. Mac: beta package, see [mac/README.md](mac/README.md). Linux: experimental, from source, see [linux/README.md](linux/README.md). Both for Goggles 3 only |
| Graphics card | Any | tried in order: NVIDIA (`h264_nvenc`), AMD (`h264_amf`), Intel (`h264_qsv`), then the processor (`libx264`, 50 fps). On AMD or Intel? Tell us how it runs. Integra and Goggles 2: NVIDIA or AMD, and since 1.8.6 the processor when the card cannot (sent to our Integra). With Intel graphics only, Intel's encoder is used when a test at the start says that it is no slower than the processor (since 1.8.7; since 1.10.4 with a second try when its pictures are too large). We have not run that part on Intel graphics: tell us how it runs |
| DJI Assistant 2 | No | Goggles 3, Integra and Goggles 2: the program works with its old driver (`libusb0_dji`), its new one (`libusb0_device`, Assistant from Aug 2023 on) and without it: then the program binds Windows' own WinUSB driver to the goggles on the first run (Windows asks once; for an Integra, which Windows calls `e3t`, since 1.10.1). A driver that is already there is never replaced. Close it before you start: it keeps the goggles to itself. Since 1.7.1 the program does not touch the goggles while it is open: it asks before it closes it, and never ends an open Assistant window by force. **Versions 1.1.0 to 1.7.0 closed it by force: never start them while Assistant is updating the goggles' firmware** |
| **DJI Goggles 3** | **Verified** | picture, head tracking, 360 video |
| DJI Goggles Integra | **Supported** (1.6.1) | run on our own Integra with the built installer; no head tracking; open *More > DJI Virtual Flight* on the goggles first |
| DJI Goggles 2 | Experimental | starts only from the Goggles screen after a risk box (or `--experimental-bridge`); try it and tell us; firmware 01.13.00.00 was seen, no claim for others |
| DJI Goggles N3 | Experimental (1.7.2+) | in the window after you accept its warning; community testers got a picture on some firmware; try it and tell us |
| Android NDK r26d | No | only for somebody who changes the files on the goggles themselves; the ready files are in `goggles-mods/dist/`. To run or change the program on the PC see [what you need](docs/your-own-copy.md#what-you-need) |

## Quick start

The easiest way is the **one-click installer** from the [download page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/) — no build tools needed. It is not published as a GitHub release; it lives on the site.

**How to start:** download the installer, install, double-click the program. A window opens (no console) and guides you: plug the goggles in, press Start. While it connects it shows the step and the seconds; Stop ends with "Stopped. The goggles are back to their own state." when the program could confirm it; if it could not, it says so and asks you to switch the goggles off and on. If you want the console, run it with `--cli` or with any option.

> **Something is broken, or you want it different?** You can press **Report a problem** in the program or [open an issue](https://github.com/AndriiShramko/shramko-goggles-link/issues/new/choose) and wait for us. Or your own AI agent can try the repair on your PC today: give it [docs/your-own-copy.md](docs/your-own-copy.md). From there it also finds the [known faults](docs/known-faults.md) and the [map of the code](docs/agent-map.md). It is a try and it may not work. The program you installed stays as it is. If it works and you let the agent send us the change, you are in [CONTRIBUTORS.md](CONTRIBUTORS.md) by name.

To run it from source instead (Git, Python 3.11 or newer, FFmpeg and adb: [the list with versions](docs/your-own-copy.md#what-you-need)):

```bash
# 1. Clone
git clone https://github.com/AndriiShramko/shramko-goggles-link
cd shramko-goggles-link

# 2. The Python packages, one line: docs/your-own-copy.md, "Take it and start it"
#    (nothing to build: the files for the goggles are in goggles-mods/dist)

# 3. Plug your DJI Goggles 3 in over USB and run the launcher
python shramko_goggles_link.py
```

The launcher detects the goggles, enables the USB-debug path, installs the receiver and starts streaming. Full agent/developer walkthrough: [AGENT_SETUP.md](AGENT_SETUP.md). You can check the Windows sender on its own, without goggles, with `python eyepiece-pc/selftest.py`.

**Goggles buttons** (1.3.1, experimental, off by default): by default the receiver leaves the goggles' buttons alone, as in 1.3.0, so leave them untouched during the picture (DJI's hidden menu still gets the presses) and stop with the window on the PC. Started with `--goggles-buttons`, the receiver takes the goggles' buttons during the picture (the 5D does nothing) and Back on the goggles ends the picture; the goggles' own screen comes back in about 15 seconds; start the program again to show the screen. This was checked from the PC with simulated presses; a finger on the buttons and the power button during the picture are not yet tried. If you try it, please tell us how it went in the [issues](https://github.com/AndriiShramko/shramko-goggles-link/issues). Run one window per PC. If you used 1.2.0 or 1.3.0, presses during the picture could have changed DJI settings; see [docs/FAQ.md](docs/FAQ.md).

**Reset:** power-cycle the goggles to end the root session; close the program, then run `python shramko_goggles_link.py --uninstall` to remove the files the program put on the goggles. Details and the recovery order: [docs/warnings.md](docs/warnings.md#what-stays-and-how-to-remove-it) and [SECURITY.md](SECURITY.md).

**Removing it from the PC:** the downloaded `.exe` runs without installing, so it is not in Windows' list of installed apps and has no uninstaller. Run `--uninstall` first (Goggles 3), then delete the `.exe` and the folders `%LOCALAPPDATA%\ShramkoGogglesLink` and `%APPDATA%\ShramkoGogglesLink`: [steps](docs/warnings.md#removing-the-program-from-the-pc).

## The window says "Waiting for the goggles"

Then Windows does not see the goggles on USB at all, and no program can change that from the PC side. After 12 seconds the window says what it sees (a DJI device that is not goggles, a device Windows could not identify, whether these goggles worked on this PC before) and what to do. The causes we found on real DJI Goggles 3, most frequent first:

| What happened | What the PC sees | What to do |
|---|---|---|
| The goggles are asleep or off. Left alone they fall asleep, and after 10 minutes asleep they switch off | nothing | put them on; if the screen stays dark, switch them on: press the power button once, then press again and hold 2 seconds |
| The goggles were switched on **before** the cable was plugged in. Their USB-C port then stays in the mode meant for a phone | nothing, although the goggles are on and the cable is good | switch the goggles off and on again with the cable connected |
| The goggles are switched off but charging from the PC | the goggles are listed, but they answer nothing | switch them on; the window continues by itself |
| A charge-only cable, a hub, a loose plug | nothing, or "Unknown USB Device" | the USB-C cable from the goggles' box, a port on the PC itself |

You do not have to start things in any order: the window waits, and goes on by itself when the goggles appear. It also brings the picture back by itself after the cable was pulled or the goggles were restarted. You can read these messages without any hardware: `python scripts/simulate_waiting.py`.

## Fly our free FPV simulator in your goggles

Shramko Goggles Link is the companion to **ShramkoGSFPV**, our free, open-source FPV drone simulator that flies inside real Gaussian-splat scans of real places. Put it on your DJI Goggles 3 with head tracking and fly it like real FPV goggles.

- Simulator on GitHub: <https://github.com/AndriiShramko/ShramkoGSFPV>
- Try the simulator: <https://gsfpv.flyreelstudio.eu>

**Related open projects (the Shramko FPV family):**

- **[Shramko Analog FPV Link](https://github.com/AndriiShramko/shramko-analog-fpv-link)** — a sibling project that shows **analog 5.8 GHz FPV** video on DJI Goggles 3 (alpha: a colour picture with the flight controller's OSD; Goggles 2 and N3 in progress, see [the table](#which-goggles-what-works)), software-first, with an honest map of what is and isn't possible. It reuses this project's goggles work; contributors welcome, no programming required. Get it through the Analog FPV panel in this app, which installs the recommended version, or read the [list of releases](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases).
- **[Shramko FPV AR](https://github.com/AndriiShramko/shramko-analog-fpv-link/tree/main/ar-gates)**: virtual race gates over the live video of an analog drone, in DJI Goggles 3. The [first alpha](https://github.com/AndriiShramko/shramko-analog-fpv-link/releases/tag/ar-gates-v0.1.0-alpha) is out: the sample room runs on a Windows PC, and nobody has flown through the gates yet. Contributors with their AI agents wanted.
- **[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV)** — the free, open-source browser FPV simulator you fly in your goggles.
- **[Shramko Goggles Link Mobile](https://github.com/AndriiShramko/shramko-goggles-link-mobile)** — your phone's screen in DJI goggles: Android phone to goggles is in progress (`--source phone` in 1.8.0, for developers only, no app yet), iPhone is planned; contributors wanted, no programming required ([the page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/phone/)). All our projects for DJI goggles on one map: [docs/ecosystem.md](docs/ecosystem.md).
- **[vista-goggles-relay](https://github.com/EklavyaSehraway/vista-goggles-relay)** — an experimental community project by @EklavyaSehraway (AGPL-3.0) that reuses this program's receiver: a Vista / Air Unit picture on Goggles 3 through DJI FPV Goggles V1 and a Mac (two USB cables, both to the Mac; not for Goggles 2 or Integra). Not live-verified: we have not run it on our own goggles ([#285](https://github.com/AndriiShramko/shramko-goggles-link/issues/285); [the exact path, limits, safety and licensing](docs/ecosystem.md)).

## For developers and AI agents

- [docs/your-own-copy.md](docs/your-own-copy.md) — repair or change the program on your own PC with your AI agent; [docs/known-faults.md](docs/known-faults.md) — what you see, why, and where it is in the code.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — the two paths, the goggles protocol, the diagram.
- [docs/STATUS.md](docs/STATUS.md) — what works, what does not, the next step.
- [docs/warnings.md](docs/warnings.md) — how it works and safety: what the program does on the goggles, what stays and how to remove it, verified firmware, warranty, the terms of use.
- [THIRD_PARTY.md](THIRD_PARTY.md) — the open-source projects this builds on and their licenses.
- [AGENTS.md](AGENTS.md), [AGENT_SETUP.md](AGENT_SETUP.md), [llms.txt](llms.txt) — map and setup for AI coding agents.
- [SECURITY.md](SECURITY.md) — responsible disclosure and what the program changes and the recovery order.
- [`scripts/fetch_upstreams.ps1`](scripts/fetch_upstreams.ps1) — fetch dependency sources at pinned commits.

## Build it with us: the team

In the first days after release, these people from the FPV community took this project further: macOS, Linux, Goggles 2 / Integra and N3. Thank you all, you are part of the team. Code by deanpayne-rgb, JF-Belanger and jonkers71, the protocol tests by Mazen-alshryfy and the N3 research by Zethrus are on main; the Linux launcher is guy111a's X11 port (#52) with Canaill51's Wayland capture (#222); the device guards of Zethrus and the work of IIIEBA and Timon-sys is in the 1.3.0 safety release; jonkers71's test fix and igoromelchuk997's report in #76 are in the 1.4.0 release; mj-hwp's macOS ScreenCaptureKit sender base (PR #64) is on main; TN000's fix of the Pause picture text (#158), devilcg's Goggles 2 notes and bridge fixes (#143, #144, #147, #148) are in the 1.6.1 line, which also builds on Canaill51's Integra test; TN000's sender fixes (#159) and receiver double-free fix (#174) are in 1.6.1 and 1.6.2; the macOS/Linux parts of K5ST3N, kot-ezhva, JF-Belanger and IIIEBA (#191), jseiden12's demuxer tests and plisek98's N3 report are in 1.6.4; TN000's colour fix (#202, #201) is in 1.6.5; crosisca's two Mac/Linux fixes (#197, #198) are on main; the rest is in progress. Exactly who did what: [CONTRIBUTORS.md](CONTRIBUTORS.md). What you can take next: [the roadmap](https://github.com/AndriiShramko/shramko-goggles-link/discussions/18).

<table><tr><td align="center"><a href="https://github.com/deanpayne-rgb"><img src="https://github.com/deanpayne-rgb.png?size=100" width="64" height="64" alt="deanpayne-rgb"><br><sub><b>deanpayne-rgb</b></sub></a><br><sub>macOS version, live on fw 1600</sub></td><td align="center"><a href="https://github.com/jonkers71"><img src="https://github.com/jonkers71.png?size=100" width="64" height="64" alt="jonkers71"><br><sub><b>jonkers71</b></sub></a><br><sub>macOS stream validator</sub></td><td align="center"><a href="https://github.com/Zeyphers"><img src="https://github.com/Zeyphers.png?size=100" width="64" height="64" alt="Zeyphers"><br><sub><b>Zeyphers</b></sub></a><br><sub>macOS, fixed-in-space screen</sub></td><td align="center"><a href="https://github.com/JF-Belanger"><img src="https://github.com/JF-Belanger.png?size=100" width="64" height="64" alt="JF-Belanger"><br><sub><b>JF-Belanger</b></sub></a><br><sub>macOS native helper, fw 1300</sub></td><td align="center"><a href="https://github.com/IIIEBA"><img src="https://github.com/IIIEBA.png?size=100" width="64" height="64" alt="IIIEBA"><br><sub><b>IIIEBA</b></sub></a><br><sub>receiver checksums (1.3.0)</sub></td><td align="center"><a href="https://github.com/devilcg"><img src="https://github.com/devilcg.png?size=100" width="64" height="64" alt="devilcg"><br><sub><b>devilcg</b></sub></a><br><sub>Goggles 2 / Integra</sub></td></tr><tr><td align="center"><a href="https://github.com/wolfik958"><img src="https://github.com/wolfik958.png?size=100" width="64" height="64" alt="wolfik958"><br><sub><b>wolfik958</b></sub></a><br><sub>Linux, fw 1300 tests</sub></td><td align="center"><a href="https://github.com/Rockthecasbahh"><img src="https://github.com/Rockthecasbahh.png?size=100" width="64" height="64" alt="Rockthecasbahh"><br><sub><b>Rockthecasbahh</b></sub></a><br><sub>Linux (Rust, in progress)</sub></td><td align="center"><a href="https://github.com/fricsamuel"><img src="https://github.com/fricsamuel.png?size=100" width="64" height="64" alt="fricsamuel"><br><sub><b>fricsamuel</b></sub></a><br><sub>Linux</sub></td><td align="center"><a href="https://github.com/Zethrus"><img src="https://github.com/Zethrus.png?size=100" width="64" height="64" alt="Zethrus"><br><sub><b>Zethrus</b></sub></a><br><sub>N3 research pack, device guards (1.3.0)</sub></td><td align="center"><a href="https://github.com/Timon-sys"><img src="https://github.com/Timon-sys.png?size=100" width="64" height="64" alt="Timon-sys"><br><sub><b>Timon-sys</b></sub></a><br><sub>WinUSB fix (1.3.0), N3 tests</sub></td></tr><tr><td align="center"><a href="https://github.com/kot-ezhva"><img src="https://github.com/kot-ezhva.png?size=100" width="64" height="64" alt="kot-ezhva"><br><sub><b>kot-ezhva</b></sub></a><br><sub>macOS helper (PR #13)</sub></td><td align="center"><a href="https://github.com/MrPepon"><img src="https://github.com/MrPepon.png?size=100" width="64" height="64" alt="MrPepon"><br><sub><b>MrPepon</b></sub></a><br><sub>N3 logs</sub></td><td align="center"><a href="https://github.com/zoladkow"><img src="https://github.com/zoladkow.png?size=100" width="64" height="64" alt="zoladkow"><br><sub><b>zoladkow</b></sub></a><br><sub>N3 log, fw 1100</sub></td><td align="center"><a href="https://github.com/Mazen-alshryfy"><img src="https://github.com/Mazen-alshryfy.png?size=100" width="64" height="64" alt="Mazen-alshryfy"><br><sub><b>Mazen-alshryfy</b></sub></a><br><sub>protocol unit tests</sub></td><td align="center"><a href="https://github.com/TN000"><img src="https://github.com/TN000.png?size=100" width="64" height="64" alt="TN000"><br><sub><b>TN000</b></sub></a><br><sub>Goggles 3 receiver fix, sender fixes</sub></td><td align="center"><a href="https://github.com/crosisca"><img src="https://github.com/crosisca.png?size=100" width="64" height="64" alt="crosisca"><br><sub><b>crosisca</b></sub></a><br><sub>faster Mac/Linux start, Mac capture fix</sub></td></tr></table>

Join them, programmer or not: an AI coding agent with a top model is enough to make a real change. How to send work and who is on which lane: [CONTRIBUTING.md](CONTRIBUTING.md). Talk to the team: [Discussions](https://github.com/AndriiShramko/shramko-goggles-link/discussions/10). Everyone is credited in [CONTRIBUTORS.md](CONTRIBUTORS.md) and in the program.

## Support financially

The project has an open fund on [Open Collective](https://opencollective.com/shramko-goggles-link), held by the fiscal host Open Source Europe; no money passes through the program or our site. The money goes to a code-signing certificate for the Windows version and to DJI Goggles N3 and Goggles 2 for testing; the other goals are voted on in [Discussion #166](https://github.com/AndriiShramko/shramko-goggles-link/discussions/166). Every contribution and every expense is public on the [fund page](https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/fund/).

In the program window (1.8.0) a **Support the project** button sits in the top bar and on the Community screen; it opens the Open Collective page in your browser. Next to it the window shows what the money goes to and the fund's balance, read from our site's public mirror of the ledger (`GET /api/fund/status`, no parameters: the site sees only your IP address and the time). The window asks for it at most once per run, and only when you open the Community screen or press the button; it does not ask at all while the About switch "Send anonymous version statistics" is off (it is off until you turn it on) or with `--no-update-check` (or `SHRAMKO_NO_UPDATE_CHECK=1`). Without an answer that line is hidden. There is no payment, no pop-up and no reminder in the program. Everyone gets the same program, with or without a contribution: a contribution buys no feature, date or early access.

## Author & working together

<img src="docs/assets/andrii-shramko.webp" alt="Andrii Shramko" width="120" height="120" align="left">

**Andrii Shramko** — I build the free [ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) FPV simulator and scan whole cities and buildings as 3D/4D Gaussian splats with drones and 360° cameras. I made this because there was no way to put a PC screen — and so my simulator — inside DJI Goggles 3, so I wrote one.

**Open to interesting people and ready to help teams build ambitious projects** — FPV, goggles and hardware integrations, splat pipelines, VR. I am open to custom development, partnerships and funding, and happy to build similar solutions for other goggles and gear. Get in touch:

- 📅 Book a call: <https://calendar.app.google/Ff729HqGk4RpzPNDA>
- 💼 LinkedIn: <https://www.linkedin.com/in/andrii-shramko/>
- ✉️ Email: zmei116@gmail.com
- 🐙 GitHub: <https://github.com/AndriiShramko>

<br clear="left">

## License

**AGPL-3.0-or-later.** This tool uses and modifies open-source projects under GPL-3.0 and AGPL-3.0 (see [THIRD_PARTY.md](THIRD_PARTY.md) and [NOTICE](NOTICE)), so it stays open under a compatible copyleft license. ffmpeg (used to capture and NVENC-encode the screen) is invoked as a **separate program** — mere aggregation under the GPL, not linked into this code. This is a standalone repository; it is not linked into the simulator's code and does not change the simulator's license. If you use it, please cite it — see [CITATION.cff](CITATION.cff).

Shramko Goggles Link is an independent, unofficial open-source project. It is not made, endorsed, sponsored or supported by DJI (SZ DJI Technology Co., Ltd.) or any of its affiliates. DJI, DJI Goggles, DJI Goggles 3, DJI Goggles 2, DJI Goggles Integra and DJI Goggles N3 are trademarks of their owner; they are used here only to say which goggles this tool works with.

This program is free software under the GNU AGPL-3.0-or-later and comes WITH NO WARRANTY, to the extent permitted by applicable law (sections 15 and 16 of the [LICENSE](LICENSE)). It is provided as is and used at your own risk; the full terms and everything the program does are in [docs/warnings.md](docs/warnings.md). Nothing here excludes liability that the law does not allow to be excluded.
