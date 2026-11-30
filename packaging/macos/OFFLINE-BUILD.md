# Offline, zero-download app — build guide (do this on a Mac)

This produces a **fully self-contained** `Shramko Goggles Link.app`: Python, PyObjC, pyusb, libusb,
ffmpeg and adb are all packed **inside** the app, so the Mac it runs on needs **nothing installed and
no internet**. Only the *build* (once, on your Mac) needs the internet.

PyInstaller can't build a macOS app from any other operating system, so this one step has to happen
on a Mac — it's a single command.

## What you need to build (not to run the result)

- A Mac (Apple Silicon or Intel).
- A Python 3. The one from Apple's Command Line Tools is fine — if you don't have it, run
  `xcode-select --install` and let it finish. (No Homebrew needed.)
- An internet connection **for the build only**.

## Build it

1. Unzip this project somewhere (e.g. your Desktop).
2. Open **Terminal** (Applications → Utilities → Terminal).
3. Type `bash ` (with a space), then drag **`packaging/macos/build_offline_app.command`** from the
   unzipped folder into the Terminal window, and press **Return**.

It sets up a temporary build environment, downloads ffmpeg + adb, and packs everything into the app.
It takes a few minutes the first time. When it finishes you'll have:

```
packaging/macos/dist/Shramko Goggles Link.app        <- the self-contained app
packaging/macos/dist/ShramkoGogglesLink-offline.zip  <- the same, zipped to share
```

## Use it / hand it out

- **On your own Mac:** drag the app into `/Applications` and open it. First launch only, if macOS
  balks, **right-click the app → Open → Open** (this is the normal step for any app not from the App
  Store). After that it opens with a plain double-click, forever, with no internet and nothing
  installed.

- **Giving it to other pilots:** sign and notarize it with your Apple Developer account, then nobody
  sees a warning. One command does all of it (sign every binary inside with the hardened runtime,
  notarize and staple the app, build a drag-to-Applications DMG, notarize and staple the DMG):

  ```bash
  bash packaging/macos/notarize_and_dmg.command
  ```

  It needs a **Developer ID Application** certificate in your keychain and, the first time, asks for
  your Apple ID, an **app-specific password** (account.apple.com > Sign-In and Security) and your
  Team ID, which it stores in the keychain. Result: `dist/ShramkoGogglesLink-<version>.dmg`.

## Notes

- The app asks for **Screen Recording** permission the first time (so it can capture your screen for
  the goggles). Allow it in System Settings → Privacy & Security → Screen Recording, then reopen.
- Everything the app needs is inside it; `~/Library/Application Support/ShramkoGogglesLink` is not used
  by the offline build.
- The on-goggles receiver (`goggles-mods/dist`) is bundled unchanged, same as every other build.
