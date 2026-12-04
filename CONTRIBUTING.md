# Contributing

Thanks for helping. This is a small project; a short issue before a large change saves work on both sides.

## Ground rules

- **`upstream/` stays unmodified.** It is Shramko Goggles Link as published. Changes to how the goggles are
  driven belong [upstream](https://github.com/AndriiShramko/shramko-goggles-link); this project wraps it.
- **Nothing new writes to the goggles.** Everything that touches them goes through the upstream code and its
  safety checks.
- **No network access** from the app or the helper.
- Contributions are licensed under AGPL-3.0-or-later, like the rest.

## Set up

```bash
brew install libusb
```

```bash
scripts/build_app.sh
```

## Tests

Write the test first, then the change. Both suites must pass:

```bash
cd backend && python3 -m unittest discover -s tests
```

```bash
cd app && swift test
```

Most tests need no goggles. If you tested with real goggles, say so in the pull request, with the firmware
version.

## Style

- Swift 6 with strict concurrency, `let` over `var`, value types; logic goes into `GogglesLinkCore` where it
  can be tested without AppKit.
- Python: standard library only in `backend/`, type annotations on new functions, frozen dataclasses.
- Small files and functions; settings are immutable values (`with(...)` returns a copy).
- Commit messages: `feat: ...`, `fix: ...`, `docs: ...`, `test: ...`, `refactor: ...`, `chore: ...`.

## Reporting bugs

Please include the macOS version, Mac model, goggles firmware, and the session log
(`~/Library/Logs/Goggles Link/session.log`). The log holds what the app's log window shows; check it for
anything you do not want to share.
