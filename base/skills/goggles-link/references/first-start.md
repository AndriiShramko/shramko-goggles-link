# The first start, step by step

For Goggles 3, Goggles Integra and Goggles 2 on Windows. For the N3 see the end of this page, for a Mac and Linux too.

## Before

1. Tell the person what a start does to their goggles and how to go back: [way-back.md](way-back.md). Wait for the yes.
2. The goggles need their own power and some air. Plan breaks (`safety.heat_and_breaks`).
3. Close other programs for the goggles, also those next to the clock. DJI Assistant 2 must not be open at the same time;
   the window offers to close it and asks first.
4. The installer comes from the download page of the project, https://drony-bydgoszcz.flyreelstudio.eu/en/dji-goggles/.
   It is not signed, so Windows warns. The page names a
   checksum to compare (`start.installer_is_not_signed`).

## The start

1. **Cable first, then power** (`start.cable_then_power`). The USB-C cable from the box, into a port on the PC itself, no
   hub and no extension.
2. **Switch the goggles on**: press once, then press again and hold (`start.switch_them_on`). A dark screen inside means
   that they sleep or are off.
   Integra and Goggles 2: open More > DJI Virtual Flight on them, the picture goes to that screen. Goggles 2 start only
   from the Goggles screen of the program, after a box about the risk that the person ticks.
3. Open the program. It waits for the goggles and goes on by itself. It only reads the list of USB devices until somebody
   presses a button.
4. The person presses **Start**.
5. Windows may ask for permission to set up a driver (`start.driver_question`). Say before what it is for. It can be given
   back later (`safety.give_the_driver_back`). The very first setup on a PC can take minutes
   (`connection.first_driver_setup_takes_minutes`).
6. The first picture takes about half a minute (`start.first_picture_half_a_minute`). Nothing is wrong before that.

## What a good start looks like

The window says that the picture runs and shows the pictures a second. The person sees the PC screen in the goggles and
moves a window on it to be sure that it is live. If the window counts and the goggles show something else, believe the
person, not the window.

## At the end

The person presses **Stop** and waits until the window says that it is over. Then the goggles off and on. Only then are
they ready to fly again.

## Goggles N3

Experimental, only from a Windows PC. Read `models.n3` and `models.n3_other_firmware` first and tell the person both. The
number of the firmware decides: with another number than the two in the rule the program stops before it touches the
goggles. That is a protection: do not look for a way around it. The start is a card of its own on the Goggles screen,
behind a warning that the person reads and answers. Ask for a report in either case: owners are our testers for the N3.

## Mac and Linux

Only Goggles 3. The Mac has a beta package (`models.mac`). If the goggles never answer, look at one setting in the goggles
first: `start.failed.mac_both_settings_off`. Linux runs from the source, with X11 as it is and
with Wayland by one option (`models.linux`, `models.failed.wayland_black_picture`).
