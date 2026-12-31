# Head tracking guide: goggles -> opentrack -> your simulator

With head tracking, turning your head turns the view in the simulator.

> Not tried live: written from the project's files and public sources, without Goggles 3.

## What you need

- A Windows PC running Shramko Goggles Link
- DJI Goggles 3. Integra has no head tracking.
- [opentrack](https://github.com/opentrack/opentrack), a free head-tracking program
- A game or simulator that reads TrackIR or freetrack

## How it works

Shramko Goggles Link sends your head position (yaw, pitch and roll, 100 times a second) to opentrack on UDP port 4242. opentrack then passes it to your simulator. Both programs must run on the same computer.

Yaw is turning left and right, pitch is looking up and down, and roll is tilting your head sideways.

## Step 1: Install opentrack

1. Open the [opentrack releases page](https://github.com/opentrack/opentrack/releases).
2. Under the latest release, open **Assets** and download the file ending in `win32-setup.exe`.
3. Run the installer and follow the steps on screen.
4. Start opentrack from the Start menu.

There is also a portable version, ending in `win32-portable.7z`.

## Step 2: Set the input

1. In opentrack, find the **Input** drop-down list.
2. Choose **UDP over network**.
3. Click the settings button next to it and check that the port is **4242**.

## Step 3: Set the output

1. Find the **Output** drop-down list.
2. Choose **freetrack 2.0 Enhanced**.
3. Click the settings button next to it.
4. Under **Select interface**, choose **Enable both** (freetrack and TrackIR).
5. If a game gets confused by having both, choose only the one it supports.
6. Click **Start**.

If Windows asks whether opentrack may use the network, you can refuse: both programs run on the same computer.

## Step 4: Center the view

1. Click **Options** and open the **Shortcuts** tab.
2. Next to **Center**, click **Bind** and press a key your simulator does not use.
3. Wear the goggles, look straight ahead and press that key.

Press it again whenever the view has drifted.

## Which simulators work?

As of 2026-12-20, public sources did not confirm opentrack support for any of the FPV simulators below ([research](research/fpv-sim-head-tracking.md)).

| Simulator | Head tracking through opentrack |
|---|---|
| VelociDrone | No head tracking mentioned in its [manual](https://www.velocidrone.com/desktop_manual) |
| Tiny Whoop GO | No head tracking listed on its [site](https://www.tinywhoopgo.com/) |
| Liftoff | A developer wrote in September 2023 that TrackIR was [planned](https://steamcommunity.com/app/410340/discussions/0/3815167348906560895/); release not confirmed |
| Uncrashed, DRL Simulator, TRYP FPV | Not confirmed |

[ShramkoGSFPV](https://github.com/AndriiShramko/ShramkoGSFPV) supports head look with Goggles 3 through Shramko Goggles Link, **without opentrack**.
