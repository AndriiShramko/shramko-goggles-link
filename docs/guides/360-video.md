# Watch 360 video in DJI Goggles 3

You can watch 360 video from a website — DeoVR or YouTube — inside DJI
Goggles 3, and turning your head turns the view. The program opens the
site in a browser it starts itself, on the monitor that is streamed
into the goggles, and the site's own player does the rest.

Head turning works on Goggles 3. DJI Goggles Integra has no head
tracking, so this guide is for Goggles 3.

You need Chrome or Edge on the PC. The program uses its own browser
profile, not yours: sign in there once and it remembers you across
sessions and updates. Without Chrome or Edge the start is refused,
nothing is started, and the window says to install Chrome.

Watching a 360 video file that is already on your PC is a different
mode (`--play360 <file>`); see the FAQ question "Can I watch a 360
video in the goggles?".

## The window way

1. Plug the goggles into the PC with the USB cable and start the
   program.
2. On the Home screen, press **Start** and wait until the picture is
   running in the goggles.
3. Open the **360** screen.
4. Press **Watch DeoVR 360**.
5. Press **Play** on the video. Advertisements and cookie questions
   are the site's: the program waits through an advertisement and
   says when head tracking is on again.
6. Press **B** in the browser window for full screen. DeoVR turns
   with your head only in full screen.

That is all. Closing the browser window ends the 360 mode; the
goggles go on showing the screen. Leaving a DeoVR video page, for
example with a click on its logo, does not close the 360 window.

## The console way

Run the program with one of these:

- `--web360` — opens DeoVR.
- `--web360=youtube` — opens YouTube.
- `--web360=<address>` — opens the address you give.

Then press Play, and press **B** for full screen on DeoVR, as above.

Options that work together with `--web360`:

- `--web360-fov <deg>` — field of view, 20 to 120, default 70.
- `--web360-display=keep` — never change the monitor mode (see
  below).
- `--web360-hook=off` — on DeoVR, use the site's own gyroscope
  setting instead.
- `--web360-predict-ms=0` — send the raw head pose, no prediction.

## Looking around

Centring works like a VR headset. The front of a film sets itself to
where you face when head tracking comes on for that film; if you are
looking far down or up at that moment, it waits until your head comes
back up. Up, down and sideways tilt always follow gravity and are
never reset.

**R** is optional: press it if the film's front is not where you want
it — for example when the goggles were not on your head as the film
started. It only turns the front to where you face now.

Keys in the browser window:

- **Z** — narrower view, **X** — wider view, **G** — 1:1.
- **R** — centre: turn the film's front to where you face.
- **B** — full screen.
- **P** — switch between the raw head pose and the pose predicted
  ahead.

There is a delay between turning your head and the picture
following, and it is noticeable. Turn slowly at first, and if you
easily get motion sick, better not to try this mode yet.

## Your monitor changes for the session

With the default setting, the program switches the streamed monitor
to 1920x1080 at the highest refresh rate of at least 60 Hz that it
offers — but only when the monitor runs below 60 Hz, is larger than
1920x1080, or is not 16:9. It says one line before the switch and
puts the mode back at the end; if the program is killed, the next
start puts it back. A monitor that already runs at 60 Hz or more
keeps its own signal: only the desktop changes its size, so black
does not turn grey. When only a TV mode is left, one line says which
setting of the video driver helps.

If a film keeps dropping many of its pictures, the program can
lower only the refresh rate for the rest of the session and says so
in one line; `--web360-display=size` keeps the size switch without
this step.

If you do not want the monitor mode changed at all, start with
`--web360-display=keep`.

## Other 360 players: head tracking by mouse dragging

Some 360 players look around when you hold the left mouse button
and drag. For those, the program can send your head turns as mouse
drags. This mode is experimental, off by default, and meant for when
the usual head tracking does not work on that player. The DeoVR and
YouTube buttons still use their own controls.

In the window: in **360 video**, paste the player's address, check
**Simulate mouse dragging for this address** and click **Watch**.
From the console:
`--web360=https://example.org/video --web360-drag=0.33,0.33` with
your video's address.

Then play the video, let any ads finish, go full screen and point
at the picture. Press **Alt+M** to start looking around with your
head, and press **Alt+M** again before clicking controls or
changing videos — the tab blocks mouse clicks while tracking.
**Alt+0** sets where you face now as the starting point without
moving the view. **Alt+X** and **Alt+Y** reverse the horizontal and
vertical axes; **Alt+[** and **Alt+]** adjust both speeds. The two
numbers after `--web360-drag=` are the horizontal and vertical
sensitivity; a negative value reverses that axis.

Losing focus, resizing the window or switching full screen pauses
tracking; press **Alt+M** to resume. The player needs a visible
canvas or video on the main page — embedded frames and touch-only
players may not work.

## If something goes wrong

- **The site's player fails** (YouTube showed "Something went
  wrong" in one of our runs): the program says so in one line. Press
  **F5** in the browser window and head tracking comes back by
  itself when the video plays. The program never clicks or reloads
  anything on the site.
- **DeoVR does not turn with your head:** make sure the video is in
  full screen — press **B**. DeoVR turns with the head only in full
  screen.
- **The program says head turns are slower until we update:**
  DeoVR changed its player. The message names the situation; the
  view still turns, and a program update is the fix.
- **The film's front is in the wrong place:** face where you want
  the front to be and press **R**.
- **The 360 video stutters, or the page is slow:** the program
  starts its browser on the high-performance graphics card itself,
  so on a laptop with two cards nothing needs to be set by hand.
  If the page still draws too slowly, the window shows one line
  with the cause and the fix — follow that line.
- **You do not want your monitor mode changed:** restart with
  `--web360-display=keep`.
- **Head tracking did not come on after the YouTube cookie
  question:** on current versions it starts on the first film
  without a reload. If a player still does not react, press **F5**.

## What the sites can see

An address on `deovr.com` that the program opens carries a mark
(`utm_source=shramko_goggles_link`) so DeoVR can see the visit came
from this program; nothing about you or your PC is in it. Addresses
on YouTube are not changed. Pressing **Watch DeoVR 360** in the
window also sends one request to the project's site so the project
can count how many people it brings to DeoVR, and one more when
the session ends with how long the browser was open and how long a
video played with head turning. No video, no address and no
account go with it. The console mode (`--web360`) sends neither
request.

## What is confirmed

On our own Goggles 3, DeoVR is confirmed: in three runs the session
set 1920x1080 at 60 Hz and put the monitor's mode back, head
tracking came on, and the head pose arrived at 100 per second; in a
further run, closing the program's window ended the session
cleanly. YouTube is experimental. Nobody wore the goggles in these
runs: the picture in the eyepiece and the view turning with your
head are not yet confirmed. Details and the current state are in
the README section "360 video from a website" and in
`docs/STATUS.md`.
