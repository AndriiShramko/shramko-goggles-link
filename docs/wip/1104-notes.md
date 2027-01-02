Repairs, mostly for things that owners told us about. 27 pull requests from 16 people are in it, and parts of two more.

## DJI Goggles 3

- **Right colours with an NVIDIA card and a 1920x1080 screen**, also when the program sets the screen to that size. Greens were too dark. In our measurement on a PC the largest error went from 39 to 1 (of 255), and the delay did not grow.
- **Analog FPV on the same goggles.** With an Analog FPV that runs on tinkerglass 0.5.0, Start ended with "this program cannot tell its state". It reads that answer now. While Analog FPV is being installed, Start does not cut in. For Analog FPV 0.8.0 and later the window says when the goggles must stay on, because their system memory is being written.
- **Take the program off again, with buttons.** Goggles screen, last card. "Remove from the goggles" deletes our files on Goggles 3. "Give the USB driver back to DJI" is for DJI Assistant 2. Until now you had to type a command.
- **A slow PC gets an even 30 pictures a second.** When capturing the screen gives far fewer than 50, the program goes down to 30 and says so on Home. When it runs steadily, it tries 50 again.
- **Older AMD drivers.** Some leave out a mark that the goggles need, and no picture came. The program finds that at the start and adds the mark itself.
- **wtfosG3 / ThirdParty.** If it runs on the goggles and the connection keeps ending, the window names it at the end and says what to do. Before, its last words were about the cable.

## DJI Goggles N3

- The window follows the picture. Before, it could stay at "Looking for the goggles", step 1 of 5, while the picture was already there.
- When no encoder of your PC can take the screen, for example because the screen is locked, Start stops before it touches the goggles' own screen, and the log gives the reason for each one. Before, it could start and send no picture.
- Intel graphics where the direct way fails, such as HD Graphics 620: better colours and sharper text.

## DJI Goggles 2 and Integra

- **A laptop with Intel graphics only.** If the Intel encoder was refused because one picture was too large, it gets a second try with smaller pictures. If that does not help, the processor does the work, as before.
- From the command line you can show one part of a wide screen: `--experimental-bridge --region 1920x1080+320+180`.

## The window, Mac and Linux

- The window speaks Hindi, its 16th language. A person translated 940 texts; the newest 127 are a machine translation. If a line reads wrong, tell us.
- About shows which version of which open project our goggles parts match.
- Settings survive an edit in Notepad. A 360 film with "fish" in its name opens. Windows from Portugal opens the window in Portuguese.
- Mac: the [instructions](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/mac/README.md) name a setting on the goggles that one owner needed before they answered, and how to remove our files. The app says that the N3 gets its picture from Windows today. The repairs in the app come with the next Mac package; the one on the site is still 1.8.0.
- Linux: the launcher names an Integra, Goggles 2 or N3 and stops, instead of an error.
- Something else is broken for you, or you want it different? [Your own AI agent can change the program on your PC](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/your-own-copy.md).

## Versions and size

- Goggles 3 parts match tinkerglass 0.4.0 (run on goggles with 0.1.1). N3: OpenN3Display 0.7.1 (compared in the code only). Integra: goggles-bridge 0.3.2 (run on goggles). Goggles 2: goggles-bridge 0.3.2 (compared in the code only).
- The right colours do not make the installer larger. With Goggles 3, an NVIDIA card and a 1920x1080 screen the program makes its own copy of FFmpeg on your PC and changes one number in it. That needs about 220 MB of free room, and the first start of the picture takes a second or two longer. On a slow PC the first picture can still have the old colours: press Stop, then Start, once. The copy goes away when you close the program. If there is no room, or Windows or a virus scanner does not allow the copy, you get the picture with the colours of 1.10.3, and the log says why.

## Who made it

- AnandPandey: the window in Hindi. kutsaltotem: a clearer line in the Turkish one.
- Mative21: the N3 on Intel graphics, tried on their own N3, and the logs that show why 1.8.6 did not start there.
- Canaill51: the part of a wide screen, tried on their own Integra; the clear answer on Linux; the sources for Linux and Mac.
- jonkers71: seven pull requests for the Mac app. Its cable advice stays on the screen, and Analog FPV starts and says why when it refuses.
- DevByPurva: Copy in Diagnostics no longer empties your clipboard. jay23606 and SanishDalvi: the phone viewer tries again until the picture plays, and says when its port is taken.
- Niyati659: a [guide to head tracking](https://github.com/AndriiShramko/shramko-goggles-link/blob/main/docs/head-tracking.md) in a simulator.
- mcasanovafan, musaaak, Kanzlemar, ysfce, CogitoErgoSum01, SaltGardenia, omerdeb: our test tools say in plain words what is wrong. omerdeb and binaryguru101 also wrote tests for the delay meter and the test video.
- TN000 measured which colours Goggles 3 expect. The colour repair stands on that. bstxzq found the setting for the Mac. Timon-sys got further on N3 firmware 01.00.0500 than our page said, and we corrected it.
- The N3 window, the slow PC, AMD and wtfosG3: each began with a report that an owner sent. Thank you.

Issues answered: #24, #26, #35, #154, #452, #453, #454, #455, #465, #466, #467, #468, #484, #485, #486, #497, #514, #515, #516, #541. Helped, still open: #7, #41, #112, #199, #240, #264, #436.

## Known open problems

- Goggles 3 can still lose the PC by themselves, and we have not found the cause. The log now shows when our sending stood still before it. Above 75 pictures a second short freezes remain.
- Goggles 3 with NVIDIA and a 1920x1080 screen: the colour still sits about 2 pixels to the left (#199).
- Goggles 2 and Integra: the colours are as in 1.10.3. We do not know yet which ones these goggles expect.
- N3: only firmware 01.00.0900 and 01.00.0400 start. On 01.00.0500 nobody has tried the picture yet.

## Checked on

What ran on our own goggles before this release is on the [release page](https://github.com/AndriiShramko/shramko-goggles-link/releases/tag/v1.10.4).

Tested by us without goggles only: N3, Goggles 2, Mac and Linux. The repairs for Intel and AMD graphics ran only in our tests, not on such a card. With an NVIDIA card we measured the new colours on a PC and have not looked at them in the goggles yet. Have one of these? Press Start, then **Report a problem**, also when it works.
