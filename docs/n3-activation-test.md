# Call for N3 owners: a 10-minute USB test

The N3 is in beta since 1.7.2: the PC screen starts from the window on firmware 01.00.0900; try it on yours and press Report a problem in either case, also when it works. Owners can help the research with the experimental tools (off by default).
If you own **DJI Goggles N3** and a Windows PC, you can help us with one short test.
Nothing needs to work perfectly — a report that says "it did not work, here is the log" is just
as valuable, because the log tells us what to fix next.

## What you are testing

We added an opt-in option (`--experimental-n3-adb`) that asks the goggles, over the USB cable,
to switch their USB port to the mode that also exposes adb. A picture on the N3 would need
that mode. To do it, the program opens a command shell on the goggles, puts three small scripts there and runs one of them.

What it changes, and how to undo it:

- the goggles keep the new USB mode until they are switched off and on;
- you can also undo it without that: `python shramko_goggles_link.py --experimental-n3-adb --stop`;
- until you undo it, a program on this PC can use a command shell with full rights on the goggles over the USB
  cable, without a password. The program asks for a shell on the cable link (192.168.60.2) only (not yet checked on an N3); if the goggles' `nc` cannot
  bind to that one address, the program says so on the console and the shell is then reachable by any device on a
  network the goggles are connected to. Either way, finish the test with `--stop` or switch the goggles off;
- on firmware 01.00.06.00 the PC keeps the address 192.168.60.1 on the network adapter of the goggles;
- the program does not write to any system partition on the goggles — it only places small text
  scripts in `/data/local/tmp`, and the goggles' own service runs them.

The new option is opt-in only. Normal GGL behavior (window, video, head tracking) does not change
at all, and nothing changes for the N3.

## What you need

- DJI Goggles N3, any firmware (note the version: Settings > About on the goggles);
- a Windows PC with Python 3.11 or newer (`python --version`);
- a good USB cable, goggles connected to a USB port of the PC (the same port you would use for GGL);
- no other DJI device on USB: the program sends the request only when the N3 is the one DJI device it sees.

## The test

```
git clone https://github.com/AndriiShramko/shramko-goggles-link.git
cd shramko-goggles-link
python shramko_goggles_link.py --experimental-n3-adb
```

Wait for the program to finish (up to a minute). Read the lines that start with `[n3]`.

**It worked** if the last line looks like this:

```
[n3] adbd=running, usb_state=rndis,mass_storage,bulk,acm,adb
```

**It did not work** if you see something like one of these instead:

```
[n3] 192.168.60.2:4444 did not answer in 20 s
[n3] the command port never answered. Is the PC on 192.168.60.1?
[n3] waiting for adb: ...
[n3] adb did not come up: ...
```

Either way, put the goggles back the way they were:

```
python shramko_goggles_link.py --experimental-n3-adb --stop
```

(or just reboot the goggles).

## Post your log (this is the part that helps)

1. Open a new issue in this repository and pick the template
   **"Test report (your goggles, your PC)"** (label `test-on-your-goggles`).
2. Fill in: program version, goggles model + firmware, your computer, and the result.
3. In the **Log** field paste every `[n3]` line you saw, and drag in the newest file from
   `%LOCALAPPDATA%\ShramkoGogglesLink\logs`.
4. That is it. Thank you — reports from real hardware are what moves this project forward, and
   you will be listed in CONTRIBUTORS.md.

Please do not paste serial numbers, e-mail addresses or your user name from paths.

## If you drive this with an AI agent, paste it this

Everything below is a self-contained instruction; the agent only runs commands and posts a report,
it does not need to change any code:

```
I own DJI Goggles N3, connected to this Windows PC by USB. Please run a short hardware
interoperability test for the open-source project Shramko Goggles Link (it is not my project, I am a
tester). On my goggles the program opens a command shell with full rights on the goggles' USB-cable
link, puts small scripts in /data/local/tmp and switches the USB mode; step 5 undoes that:

1. git clone https://github.com/AndriiShramko/shramko-goggles-link.git
2. cd shramko-goggles-link
3. python shramko_goggles_link.py --experimental-n3-adb
   The program talks only to the goggles over the USB link (no internet access, no downloads).
   Wait until it exits; it can take up to a minute.
4. Save every console line, especially the lines starting with "[n3]".
   Exit code 0 means the test worked; exit code 1 means it did not and the reason is printed —
   both outcomes are useful and I want the report either way.
5. Return the goggles to their normal USB mode:
   python shramko_goggles_link.py --experimental-n3-adb --stop
6. In GitHub repository AndriiShramko/shramko-goggles-link, open a new issue using the
   "Test report (your goggles, your PC)" template. Fill in the goggles firmware version
   (Settings > About on the goggles), my computer details, the result, and paste the console
   lines into the Log field. Do not include serial numbers or user names from paths.

Do not edit or refactor any files — this is a test run and a report, not a development task.
```

## What happens with your reports

Reports go into the same queue as everything else for the N3. They show on which firmware the USB
mode switch works. We promise nothing about it.
