# Goggles menu-bar app (macOS)

A small 🥽 icon in the top menu bar. Click it to:
- **Start / Stop** streaming your Mac screen into DJI Goggles 3
- **Screen**: your desktop, or a test pattern
- **Zoom**: whole screen / 1.5x / 2x (makes things bigger in the goggles)

The icon colour shows what's happening: 🥽 idle, 🟡 starting, 🟢 live, 🔴 a problem.

## Run it
Double-click **mac/Goggles.app**. First time, macOS may warn it's from an
unidentified developer: right-click the app → **Open** → **Open**. After that a normal
double-click works. To keep it handy, drag Goggles.app to your Applications folder or Dock.

Plug the goggles in and power them on first. Output/errors are logged to
`/tmp/goggles-menubar.log`. Full details for each run are in CLAUDE.md.
