"""Screen capture by the app's own helper (gl-capture) instead of ffmpeg.

The upstream sender builds every encoder process, the stream and its 6-frame probes alike, with
`eyepiece_pc.encoder_command`. `install` wraps that function at runtime: for a screen grab with
Apple's encoder it returns the helper's command line, which writes the same raw Annex-B H.264 to
stdout. Everything else (test picture, x264, FLV framing) stays with ffmpeg, framed by gl_picture.
The upstream file itself is not changed.
"""
import inspect
import os
from dataclasses import dataclass, field
from typing import Any, Callable, List, Mapping, Optional

import gl_picture

HELPER_ENCODER = 'h264_videotoolbox'
HELPER_GRAB = 'avfoundation'
HELPER_FRAMING = 'annexb'
# What the helper says on stderr when its window is closed (CaptureOptions.windowClosed in the Swift core); the sender
# repeats an encoder's last line in its log, and gl_session ends the session on it.
WINDOW_CLOSED_LINE = 'the chosen window is not open any more'


@dataclass(frozen=True)
class Capture:
    """What the helper captures: a display (the sender's choice) or one window, and the framing."""
    helper: str
    window: Optional[int] = None
    picture: gl_picture.Picture = field(default_factory=gl_picture.Picture)
    show_fps: bool = False      # write the rate of sent pictures into the corner of the picture

    def __post_init__(self) -> None:
        if not self.helper:
            raise ValueError('the capture helper needs a path')
        if self.window is not None and self.window <= 0:
            raise ValueError('window id must be positive, got %r' % (self.window,))


def window_id(text: Any) -> int:
    """argparse type: a window id as macOS gives it (a positive integer)."""
    value = int(text)
    if value <= 0:
        raise ValueError('window id must be positive, got %r' % (text,))
    return value


def is_usable(helper: str, is_file: Callable[[str], bool] = os.path.isfile,
              can_run: Callable[[str], bool] = lambda path: os.access(path, os.X_OK)) -> bool:
    return bool(helper) and is_file(helper) and can_run(helper)


def says_window_closed(line: Any) -> bool:
    return WINDOW_CLOSED_LINE in str(line or '')


def takes_over(call: Mapping[str, Any], window: Optional[int] = None) -> bool:
    """True when the helper can stand in for the ffmpeg command these arguments ask for.

    ffmpeg can only grab a whole screen. So for one window the helper stands in whatever the encoder and the
    grabber, and what it cannot do is refused: one window must never become the whole screen without a word."""
    if window is not None and call.get('source') == 'desktop':
        if call.get('framing') != HELPER_FRAMING or call.get('pipe_input'):
            raise ValueError('one window can only be sent as a plain H.264 stream')
        return True
    return (call.get('source') == 'desktop' and call.get('capture') == HELPER_GRAB
            and call.get('encoder') == HELPER_ENCODER and call.get('framing') == HELPER_FRAMING
            and not call.get('pipe_input'))


def helper_command(capture: Capture, call: Mapping[str, Any]) -> List[str]:
    """The helper's command line for one `encoder_command` call (`call`: its arguments by name)."""
    target = (['--window', str(capture.window)] if capture.window is not None
              else ['--display', str(int(call['display']))])
    command = [capture.helper, 'stream'] + target + [
        '--fps', str(int(call['fps'])),
        '--mbit', str(int(call['mbit'])),
        # whole seconds only (gl-capture); the sender's testers may ask for 0.5 (--keyframe-interval)
        '--keyframe-seconds', str(max(1, int(round(call['keyframe_s'])))),
        '--picture', capture.picture.mode,
        '--zoom', '%g' % max(float(call.get('zoom') or 1.0), 1.0),
        '--pan-x', '%g' % capture.picture.pan_x,
        '--pan-y', '%g' % capture.picture.pan_y,
    ]
    frames = int(call.get('frames') or 0)
    limited = ['--frames', str(frames)] if frames > 0 else []
    discarded = ['--discard'] if call.get('out') == 'null' else []
    # not in a probe: its pictures are thrown away
    stamped = ['--show-fps'] if capture.show_fps and not discarded else []
    return command + limited + discarded + stamped


def install(sender: Any, capture: Capture, log: Callable[[str], None]) -> None:
    """Make `sender` (the upstream eyepiece_pc module) start the helper for screen grabs."""
    original = sender.encoder_command
    signature = inspect.signature(original)

    def encoder_command(*args: Any, **kwargs: Any) -> List[str]:
        bound = signature.bind(*args, **kwargs)
        bound.apply_defaults()
        if takes_over(bound.arguments, capture.window):
            return helper_command(capture, bound.arguments)
        return gl_picture.rewrite(original(*args, **kwargs), capture.picture)

    sender.encoder_command = encoder_command
    what = 'window %d' % capture.window if capture.window is not None else 'the screen'
    log('Capture: built-in (%s), picture %s, position %g / %g.'
        % (what, capture.picture.mode, capture.picture.pan_x, capture.picture.pan_y))
