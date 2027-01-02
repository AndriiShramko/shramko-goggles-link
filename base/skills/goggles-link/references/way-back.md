# What is changed, and the way back

Tell the short form before the first Start. Read the named rules for the details, they carry the source.

## Short form to say to the person

"The program shows your PC screen in the goggles until you press Stop. It does not touch the system partition of the
goggles and not DJI's firmware. After Stop, switch the goggles off and on, and they are as before for flying. On Goggles 3
a few files stay, and a button removes them. On the PC it may set up a USB driver, and a button gives it back. The program is not
from DJI, and using it may affect the DJI warranty."

## What changes, and how it goes away

| What | Where | The way back | Rule |
|---|---|---|---|
| Service mode, and one protection relaxed while the picture runs | Goggles 3, in memory | goggles off and on | `safety.what_a_start_changes` |
| A few files of the program | Goggles 3 | the button "Remove from the goggles" on the Goggles screen | `safety.remove_from_the_goggles` |
| Nothing installed | Integra, Goggles 2 | Stop, then goggles off and on | `models.integra`, `models.goggles_2` |
| The access for developers stays on after Stop | N3, experimental | goggles off; until then connect them only to the person's own PC | `models.n3` |
| The USB driver | PC | the button "Give the USB driver back to DJI" on the Goggles screen | `safety.give_the_driver_back` |
| The program, its settings and logs | PC | delete one file and two folders, there is no uninstaller | `safety.remove_from_the_pc` |
| Analog FPV, paused until power-off | Goggles 3 | goggles off and on, ANALOG is back in the menu | `beside.analog_fpv_may_stay` |

## The order when the person wants everything gone

1. Stop, and wait until the window says that it is over.
2. Goggles off and on, cable in.
3. Goggles 3: "Remove from the goggles". The person presses it and keeps the cable in until the window says that it
   has finished.
4. "Give the USB driver back to DJI", if they use DJI Assistant 2.
5. Goggles off and on once more, then a look: do they show their own menu and the picture from the drone?
6. Delete the program and its two folders (`safety.remove_from_the_pc`). It comes last: without the program its buttons
   are gone too.

## When the program crashed or the cable came out

Switch the goggles off and on. What ran in their memory ends with that. Then open the program again and look what it says
(`safety.way_back`).

## When something looks wrong with the goggles

Go the way of `safety.way_back` and no other: Stop, off and on, remove our files. Goggles that stay dark after a long
session get a charger first. Still wrong? Then DJI Assistant 2 or the support of DJI, and a report to us so that we learn
of it. About the warranty see `safety.warranty`.
