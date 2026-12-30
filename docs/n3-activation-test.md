# Call for N3 owners: a 10-minute USB test

The N3 is in beta since 1.7.2: the PC screen starts from the window on firmware 01.00.0900; try it on yours and press Report a problem in either case, also when it works. Owners can help the research with the experimental tools (off by default).
If you own **DJI Goggles N3** and a Windows PC, you can help us with one short test.
Nothing needs to work perfectly — a report that says "it did not work, here is the log" is just
as valuable, because the log tells us what to fix next.

## What you are testing

We added an opt-in option (`--experimental-n3-adb`) that opens a root command shell on the goggles over
the USB-cable link, on the stock RNDIS USB composition; it does not change the USB composition at all.
To do it, the program asks the goggles' own service to start a root command listener on the cable link;
it places a small helper script in `/data/local/tmp` only when you undo the test with `--stop`, and
removes it again. The option needs your firmware number: `--n3-firmware=<firmware>` (Settings > About on
the goggles); on a firmware that is not confirmed, the program refuses before any USB activity.

What it changes, and how to undo it:

- you can undo it: `python shramko_goggles_link.py --experimental-n3-adb --stop`;
- until you undo it, a program on this PC can use a command shell with full rights on the goggles over the USB
  cable, without a password. The program asks for a shell on the cable link (192.168.60.2) only (not yet checked on an N3); if the goggles' `nc` cannot
  bind to that one address, the program says so on the console and the shell is then reachable by any device on a
  network the goggles are connected to. Either way, finish the test with `--stop` or switch the goggles off;
- on firmware 01.00.06.00 the PC keeps the address 192.168.60.1 on the network adapter of the goggles;
- the program does not write to any system partition on the goggles — the only thing it ever writes is a
  small text script in `/data/local/tmp`, and only when you run `--stop`.

The new option is opt-in only. Normal GGL behavior (window, video, head tracking) does not change
at all, and nothing changes for the N3.

## What you need

- DJI Goggles N3, any firmware (note the version: Settings > About on the goggles);
- a Windows PC with Python 3.11 or newer (`python --version`);
- **Administrator rights** on the Windows PC: when the PC has no 192.168.60.x address, the program sets
  192.168.60.1/24 on the goggles' network adapter, and that needs Administrator; if it cannot, the
  program prints a hint about Administrator;
- **the libusb0 driver** for the N3's USB interface (installed with Zadig -> libusb0). A WinUSB driver
  installed for OpenN3Display does not fit this mode;
- a good USB cable, goggles connected to a USB port of the PC (the same port you would use for GGL);
- no other DJI device on USB: the program sends the request only when the N3 is the one DJI device it sees.

## The test

```
git clone https://github.com/AndriiShramko/shramko-goggles-link.git
cd shramko-goggles-link
python shramko_goggles_link.py --experimental-n3-adb --n3-firmware=01.00.0900
```

(The example uses firmware 01.00.0900 — put your own firmware number from Settings > About. The gate
accepts only confirmed firmware versions.)

Wait for the program to finish (up to a minute). Read the lines that start with `[n3]`.

**It worked** if the last `[n3]` lines look like this:

```
[n3] command channel: uid=0(root) gid=0(root) ...
[n3] root command channel is up over the stock RNDIS composition; the USB composition was not changed ...
```

**It did not work** if you see something like one of these instead:

```
[n3] 192.168.60.2:4444 did not answer in 20 s
[n3] the command port never answered. Is the PC on 192.168.60.1?
[n3] The experimental N3 picture needs your firmware number first ... run again with that number
     (console: --n3-firmware=01.00.0900). It runs only on 01.00.0400, 01.00.0900.
```

Either way, put the goggles back the way they were:

```
python shramko_goggles_link.py --experimental-n3-adb --stop
```

`--stop` prints whether it confirmed that the goggles came back: the DJI screen running again, the helper
files removed, the command channel closed. It exits with 0 only then; if it could not confirm, it tells you
to switch the goggles off and on.

If you switch the goggles off without running `--stop`, a few small text scripts may stay in
`/data/local/tmp` (never in `/system`). The next successful `--stop` or the next successful activation
removes them; a normal `--stop` leaves nothing of ours behind.

## If the command channel does not answer, or `--stop` did not work

The command channel is the link the program uses to reach the shell on the goggles. If it does not
answer, the program could not reach the shell, so `--stop` cannot confirm that the goggles came back:
it exits with 1 and prints a message (usually: switch the goggles off and on). What to do:

- switch the goggles off and on (power button);
- check that the DJI screen is back on the goggles;
- check the USB cable and USB port, and that the libusb0 driver is installed;
- if the channel came back, run `python shramko_goggles_link.py --experimental-n3-adb --stop` again;
- then send the log as described below.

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
tester). On my goggles the program opens a root command shell with full rights over the goggles'
USB-cable link on the stock RNDIS composition (it does not change the USB composition) and puts
small scripts in /data/local/tmp; step 5 undoes that:

1. git clone https://github.com/AndriiShramko/shramko-goggles-link.git
2. cd shramko-goggles-link
3. python shramko_goggles_link.py --experimental-n3-adb --n3-firmware=01.00.0900
   The program talks only to the goggles over the USB link (no internet access, no downloads).
   Wait until it exits; it can take up to a minute.
4. Save every console line, especially the lines starting with "[n3]".
   Exit code 0 means the test confirmed that the root command shell came up; exit code 1 means it did
   not and the reason is printed — both outcomes are useful and I want the report either way.
5. Undo the test:
   python shramko_goggles_link.py --experimental-n3-adb --stop
   Exit code 0 means --stop confirmed the goggles came back; otherwise follow the printed message
   (usually: switch the goggles off and on).
6. In GitHub repository AndriiShramko/shramko-goggles-link, open a new issue using the
   "Test report (your goggles, your PC)" template. Fill in the goggles firmware version
   (Settings > About on the goggles), my computer details, the result, and paste the console
   lines into the Log field. Do not include serial numbers or user names from paths.

Do not edit or refactor any files — this is a test run and a report, not a development task.
```

## What happens with your reports

Reports go into the same queue as everything else for the N3. They show on which firmware the
command shell opens. We promise nothing about it.
