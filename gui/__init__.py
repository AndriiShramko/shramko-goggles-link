"""Shramko Goggles Link window (train GUI). Lead contract file: lanes do not edit it.

`launch(argv)` is what the launcher calls for `--gui` (opt-in in the contract commit; the default start stays the
console until lane A lands). It imports lane A's host lazily: until `gui/host.py` exists it says so and returns 2,
having touched nothing (no instance guard, no USB, no adb, no goggles).
"""

WINDOW_MISSING = ('The program window is not in this build yet. Nothing was started.\n'
                  '  Start without --gui for the console version.')


def launch(argv):
    """Run the window with the launcher's remaining arguments (without --gui). Returns the exit code."""
    try:
        from gui import host
    except ImportError:
        print(WINDOW_MISSING)
        return 2
    return host.main(list(argv))
