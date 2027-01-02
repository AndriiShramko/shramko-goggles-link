# Linux launcher (DJI Goggles 3)

The Linux launcher runs from a checkout of this repository. It needs no USB driver: a udev rule gives your user
access to the goggles.

```bash
bash linux/setup.sh                                   # ffmpeg, adb, libusb, the venv, the udev rule
.venv/bin/python linux/goggles_link_linux.py --detect # read-only: is it the goggles, which firmware
.venv/bin/python linux/goggles_link_linux.py          # deploy the receiver and stream the screen
```

Only Goggles 3 are supported by this launcher. Integra and Goggles 2 go through the Windows program. The N3 (beta) starts from the Windows program.
With one of these on USB the launcher says so and stops; it never switches them to service mode.

## X11 or Wayland

`echo $XDG_SESSION_TYPE` tells which session you are in.

- **X11:** the default grabber, `x11grab`, captures the screen. `--region WxH+X+Y` grabs one part of it.
- **Wayland** (default on recent KDE Plasma and GNOME): `x11grab` only sees XWayland and sends a **black picture**.
  The launcher therefore stops before anything starts, with one line that points to `--capture pipewire`. If
  you still want `x11grab`, give `--capture x11grab` and it runs.

## `--capture pipewire` (Wayland)

```bash
.venv/bin/python linux/goggles_link_linux.py --capture pipewire
```

The screen is shared through your desktop's screen-share portal (xdg-desktop-portal), as a video call shares it:

- On the **first run**, your desktop asks which screen to share. Pick one within 30 s. The choice is kept
  (a restore token in `~/.config/shramko-goggles-link/pipewire-restore-token`, readable only by you), so the next
  runs start without the dialog. To choose again, delete that file.
- Stopping the share from your desktop (the tray icon in KDE, the top bar in GNOME) ends the stream with one line.
  Cancelling the dialog does the same.
- `--region` does not apply (pick the screen in the dialog). `--zoom`, `--pan`, the encoders and their settings
  work as with `x11grab`. `--world` is not available with it yet.

It needs PyGObject and GStreamer's PipeWire plugin for the **system** `python3` (a small helper,
`linux/portal_capture.py`, runs under it; the venv stays as it is), and the portal with your desktop's backend:

| Distribution | Packages |
|---|---|
| Debian, Ubuntu | `python3-gi gir1.2-gstreamer-1.0 gstreamer1.0-plugins-base gstreamer1.0-pipewire xdg-desktop-portal` + `xdg-desktop-portal-kde`, `-gnome` or `-wlr` |
| Fedora | `python3-gobject gstreamer1-plugins-base pipewire-gstreamer xdg-desktop-portal` + the backend |
| Arch | `python-gobject gst-plugins-base gst-plugin-pipewire xdg-desktop-portal` + the backend |

`bash linux/setup.sh --check-wayland` names what is missing on your system. It installs nothing; the full
`setup.sh` runs the same check at its end.

Checked so far (2026-12): KDE Plasma 6 on Wayland, NVIDIA (NVENC), up to the encoder. Not yet run with goggles,
and not yet on GNOME or with VAAPI.
