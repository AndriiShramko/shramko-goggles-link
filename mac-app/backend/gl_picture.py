"""Picture framing: which part of the Mac's screen the goggles show.

The goggles show 16:9. The upstream sender always fits the whole screen into that (bars on a
screen of another shape) and can zoom into the centre; choosing the part is Linux-only there.
This module adds, without touching the upstream files:

    fit   the whole screen, with bars where the shapes differ (upstream's own picture)
    fill  a 16:9 part of the screen fills the goggles, no bars

and a position (0 = left / top, 0.5 = centre, 1 = right / bottom) for the part that is shown
whenever something is cut off: by `fill`, or by the sender's `--zoom`.

How: the sender builds its ffmpeg command in `encoder_command`. `install` puts a wrapper in front
of it that swaps the fit filter in the finished command. The zoom stays the sender's option and is
read back from its filter. A command without the known filter is passed on as it is.

Part of Goggles Link for Mac (AGPL-3.0-or-later), built on Shramko Goggles Link.
"""
import math
import re
from dataclasses import dataclass
from typing import Any, Callable, List, Sequence

FIT, FILL = 'fit', 'fill'
MODES = (FIT, FILL)
CENTRE = 0.5
FILTER_FLAG = '-vf'

# The fit filter of upstream's encoder_command, with its optional centred zoom crop in front.
_UPSTREAM_FIT = re.compile(
    r'(?:crop=iw/(?P<zoom>[0-9.]+):ih/[0-9.]+,)?'
    r'(?P<fit>scale=(?P<width>\d+):(?P<height>\d+):force_original_aspect_ratio=decrease:flags=bicubic,'
    r'pad=\d+:\d+:\(ow-iw\)/2:\(oh-ih\)/2)')


def unit_interval(text: Any) -> float:
    """A position between 0 and 1, from a number or its text. ValueError for anything else."""
    value = float(text)
    if math.isnan(value) or not 0.0 <= value <= 1.0:
        raise ValueError('a position must be between 0 and 1, not %r' % (text,))
    return value


@dataclass(frozen=True)
class Picture:
    mode: str = FIT
    pan_x: float = CENTRE
    pan_y: float = CENTRE

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise ValueError('unknown picture mode: %r' % (self.mode,))
        unit_interval(self.pan_x)
        unit_interval(self.pan_y)

    @property
    def is_default(self) -> bool:
        return self == Picture()


def _position(picture: Picture) -> str:
    return '(iw-ow)*%g:(ih-oh)*%g' % (picture.pan_x, picture.pan_y)


def _replacement(match: 're.Match[str]', picture: Picture) -> str:
    zoom, width, height = match.group('zoom'), match.group('width'), match.group('height')
    if picture.mode == FILL:
        scale = zoom or '1'
        return ('crop=min(iw\\,ih*%s/%s)/%s:min(ih\\,iw*%s/%s)/%s:%s,scale=%s:%s:flags=bicubic'
                % (width, height, scale, height, width, scale, _position(picture), width, height))
    if zoom is None:
        return match.group(0)       # the whole screen is shown: there is nothing to position
    return 'crop=iw/%s:ih/%s:%s,%s' % (zoom, zoom, _position(picture), match.group('fit'))


def rewrite(command: Sequence[str], picture: Picture) -> List[str]:
    """`command` with its fit filter replaced for `picture`. Always a new list; the same content
    when the picture is the default or the command has no fit filter we know."""
    result = list(command)
    if picture.is_default or FILTER_FLAG not in result[:-1]:
        return result
    at = result.index(FILTER_FLAG) + 1
    result[at] = _UPSTREAM_FIT.sub(lambda m: _replacement(m, picture), result[at], count=1)
    return result


def _is_screen_grab(command: Sequence[str]) -> bool:
    return 'avfoundation' in command


def install(sender: Any, picture: Picture, log: Callable[[str], None]) -> None:
    """Make `sender` (the upstream eyepiece_pc module) build its ffmpeg commands for `picture`.
    The default picture installs nothing."""
    if picture.is_default:
        return
    original = sender.encoder_command
    warned: List[bool] = []

    def encoder_command(*args: Any, **kwargs: Any) -> List[str]:
        command = original(*args, **kwargs)
        changed = rewrite(command, picture)
        if changed == list(command) and _is_screen_grab(command) and not warned:
            unzoomed_fit = picture.mode == FIT and _UPSTREAM_FIT.search(' '.join(command)) is not None
            if not unzoomed_fit:
                warned.append(True)
                log('Picture setting not applied: the sender builds a filter this version does not know.')
        return changed

    sender.encoder_command = encoder_command
    log('Picture: %s, position %g / %g.' % (picture.mode, picture.pan_x, picture.pan_y))
