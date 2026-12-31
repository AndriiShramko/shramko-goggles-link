# Kit for creators: filming Shramko Goggles Link

Thanks for looking at this. This page is for YouTubers, bloggers and teachers who want to film a tutorial or a review. It has the steps for each scene, the limits we know about (so nothing breaks on camera by surprise), material you can use, and how to reach us while you film.

Nothing here is paid and nothing is required. Say what you think, good or bad. We only ask that facts about the program are correct, and we're happy to check a draft if you want.

## What it is, in one breath

A free, open-source Windows app for pilots with DJI goggles. It puts your PC into **DJI Goggles 3** over the goggles' own USB cable: any simulator, 360 videos that turn with your head, our browser FPV simulator with head tracking, and (alpha, bench only) an analog 5.8 GHz picture through the goggles' own radio. An open community builds it: 40+ people have code in it (this repo and its analog sister project), and there were 18 releases in the last 14 days (counted on 2026-12-14).

- Download (Windows): https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/
- Code: https://github.com/AndriiShramko/shramko-goggles-link
- Discord: https://discord.gg/rRDyyAXRv5

Not made or supported by DJI. Please say that once in your video or post.

What it does to the goggles, in plain words: to stream, the program puts Goggles 3 into a service mode (root USB debugging until you switch them off), relaxes one security setting (SELinux) while it runs, and copies small receiver files to the goggles that stay until you run the program with `--uninstall`. It does not flash or change DJI firmware. It's unofficial and may affect your DJI warranty. Details: [docs/warnings.md](../warnings.md).

## What you need

| For | You need |
|---|---|
| Everything | DJI Goggles 3 and their USB-C cable (data, not charge-only), a Windows 10 or 11 PC (64-bit). On Goggles 3 any graphics card works: NVIDIA and the processor encoder are tested by us; AMD and Intel encoders are built in, not tested by us |
| 360 videos | Chrome or Edge on the PC |
| Simulator | Nothing to install: it runs in the browser. A radio over USB if you have one (EdgeTX/OpenTX as a USB joystick), or a gamepad |
| Analog | Goggles 3 on firmware 01.00.1600. On 01.00.1400 the panel shows the version and its notes, but no Start yet. An analog camera and video transmitter on the bench, props off |
| Your own scan | A phone or a 360 camera, a free SuperSplat account |

Goggles Integra: the PC screen works, **no head tracking**. It needs an NVIDIA or AMD graphics card and DJI's own USB driver: install DJI Assistant 2 once for the driver, close it before Start, and open More > DJI Virtual Flight on the goggles. Goggles 2: experimental. Goggles N3: in beta since 1.7.2: the PC screen starts from the window on firmware 01.00.0900; try it on yours and press Report a problem in either case, also when it works. Mac: a community beta (1.6.5, Goggles 3, no analog panel), tested by our users, not by us (we build and test on Windows). Linux: experimental, from source, Goggles 3 only, not run on goggles by us.

## Six scenes you can film

Each one stands alone. Pick what fits your channel.

### 1. Your PC in the goggles, and a 360 video that turns with your head
1. Connect the goggles with the USB cable, switch them on, start Shramko Goggles Link. Press Start: after a short setup your desktop is in the goggles.
2. Open the **360 video** screen in the program, press **Watch DeoVR 360**. The program opens its own browser window.
3. Press play yourself, then **B** for full screen: in DeoVR the view turns with your head only in full screen.
4. **R** centres the view; usually you don't need it.

On camera: show the desktop on the monitor and the same desktop in the goggles, then a 360 film. DeoVR is the path we checked. YouTube 360 is experimental: start the program from a terminal with `--web360=youtube`.

### 2. A simulator with your head as the FPV camera
1. While the picture is in the goggles, open the **Simulator** screen and start our simulator ShramkoGSFPV in the program's window.
2. Turning your head turns the FPV camera. In the simulator: Settings > Camera > "Goggles gyro", on by default. **R** back to start and centre, **Shift+R** centre only.
3. Other simulators: anything you run on the PC shows in the goggles. Head tracking can reach them through opentrack (install it, input UDP port 4242), on Goggles 3, and only if the simulator supports head tracking.

### 3. Analog 5.8 GHz in DJI Goggles 3 (alpha, bench only)
1. Close DJI Assistant 2 first. In the program open **Analog FPV**, press **Check my goggles**. The panel names your goggles and firmware and shows only the versions made for it.
2. Read **Before you start**. Pick **Try it: gone after power-off** first. Tick the consent and press **Start analog**. Keep the USB cable in until the window says Running or Done.
3. Props off, drone on the bench: power the analog drone, pick **ANALOG** in the goggles' menu, pick your video transmitter's band and channel.
4. To end analog: press **Stop analog** in the program, then switch the goggles off and on before you fly a DJI drone (a relaxed security setting stays until then). If you switched the goggles off without Stop analog, open Analog FPV, press **Check my goggles** and then **Clean up** before you start the PC screen again.

Say on camera: this is an alpha for the bench. Don't fly with it: the picture can freeze or stop at any moment, and nobody has measured the delay. It's unofficial, it may affect your DJI warranty, and the risk is yours. The program does not change your DJI firmware.

**Keep it: stays after power-off** (Install) writes analog files to the goggles and starts ANALOG at every power-on; while it is installed, one security setting of the goggles stays relaxed at every power-on. The window first saves a copy of the start-up files. Film it only if you're comfortable with that, and show **Remove**, then switch the goggles off and on: they start as stock DJI. Press Remove before any DJI firmware update.

New analog versions reach the program by themselves from a signed list, without a new Goggles Link release, so the version in your video may be newer than this page.

### 4. Fly your own spot
1. Scan a place with a phone or a 360 camera (for example Scaniverse, free) and publish it in SuperSplat.
2. Paste the scene link into the simulator. Walls are built in the browser for scans up to about 4 million splats.
3. **[** and **]** change the scale, so a small object can feel like a big building.
4. Fly it in the goggles with scene 2.

Our own scans you can use: Tunis, Modlinek Villa, Winter Garden, Opole Cathedral (CC BY 4.0, credit "Andrii Shramko").

### 5. Gates and a lap timer
1. In a scan with walls (published with the scene, or built in the browser), **Shift+G** generates a course of gates with START and FINISH; a lap timer runs.
2. **Shift+B** opens the course editor: move gates by hand and "Save as my course".
3. The generator is young: if gates land in a badly scanned part, generate again or move them in the editor.

There are no leaderboards yet, so please don't promise them to viewers.

### 6. Join the development without coding
1. Most open issues have a level: from a $20 AI chat (research, tests on your goggles, translations) to top-plan coding agents, plus a few expert tasks. Start: https://github.com/AndriiShramko/shramko-goggles-link/discussions/55
2. Most tasks have a ready prompt: paste it into your own AI agent and send what it made as a pull request. We review it, and if it fits it goes into the next release with your name in CONTRIBUTORS and in the program.
3. Your viewers can do the same. Tell us your main wish in the email thread and we'll open it as an issue labelled `requested-by:<your channel>` with a prompt your viewers can pick up. When it lands, that's a second video if you want one.

## Known limits (so nothing surprises you on camera)

- **First start with Goggles 3 on a PC without DJI software:** Windows asks once to confirm a driver; say yes. Integra needs DJI Assistant 2 installed once (see above).
- **"Waiting for the goggles":** Windows doesn't see them on USB. Keep the cable in, switch the goggles off and on, leave the window open.
- **Goggles asleep:** without a head inside they sleep and switch off after about 10 minutes. Keep them on your head or wake them before a take.
- **Full-screen games** that change the screen mode: the picture comes back after a moment; a windowed game or 1920x1080 is smoother.
- **360:** DeoVR turns with the head only in full screen (B). Head-turn delay in 360 is noticeable and not measured with a camera; if you get motion sick, keep it short.
- **Integra:** PC picture yes, head tracking no.
- **Analog and the PC screen don't run at the same time.** While analog runs (Try) or is kept on the goggles (Keep), Start of the PC screen is refused with a text that says why. After Try: press Stop analog (if you switched the goggles off instead, see the next line). After Keep: Remove, then off and on.
- **Analog, goggles switched off instead of Stop analog:** empty analog folders stay on them and the PC screen is still refused. Open Analog FPV, press Check my goggles, then **Clean up**, then Start again.
- **Analog:** bench only, props off; only the firmware the panel names (01.00.1600 has Start).
- **Mac:** beta, tested by community members, no analog panel yet; tell your viewers so.

## Material you can use

- App icon: [`packaging/icon/shramko-goggles-link.png`](../../packaging/icon/shramko-goggles-link.png) (this repo).
- Author photo: [`docs/assets/andrii-shramko.webp`](../assets/andrii-shramko.webp).
- Demo video (Andrii, 16:9): https://youtu.be/kaMC9F0RkKg
- Simulator: https://gsfpv.flyreelstudio.eu
- Analog page: https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/#analog

Filming tip: for scenes 1, 2, 4 and 5 the goggles show your PC screen, so a screen recording of the PC is the goggles' view. For analog the picture exists only in the goggles: film through an eyepiece with a phone or an action camera.

## Direct line while you film

- Reply in the email thread with Andrii, or write in Discord: https://discord.gg/rRDyyAXRv5
- Something broke during a shoot: press **Report a problem** in the program (you see the text before it's sent) and tell us. In the analog panel, **Send what I saw** fills in the analog version, firmware and mode (no serial numbers, no paths). We'll look at it for the next release; we don't promise a date.
- Want a fact checked before you publish? Send a draft or a timestamp list. We only check facts, never your opinion.

## After you publish

Send us the link. With your consent you get a card on our supporters wall and a line in "Reviews by other pilots" in the main README, and Andrii may share it in his groups. Your page stays a draft (not indexed, not on the wall) until you say yes, and we change or remove it whenever you ask.

## Please don't say (it isn't true yet)

"Official DJI", "fly analog with it", "works on any goggles", "works on Mac" without "beta", "no root", "fully reversible", latency numbers for analog or 360, "zero lag", leaderboards in the simulator.

Credits: the analog part is built with our sister project Shramko Analog FPV Link and tinkerglass (AGPL-3.0); tinkerglass by Zuim, analog mod by MacieGx, based on toolya (toolya.dev) and natartos by grom-labs.
