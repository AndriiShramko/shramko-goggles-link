"""User-facing streamer failures, independent of AppKit and diagnostic tracebacks."""


def failure_message(lines, code=None):
    text = '\n'.join(lines).lower()
    if 'virtual flight size limit' in text or 'encoded frames exceed' in text:
        return ('Video could not start',
                'The video could not fit this goggles connection after automatic adjustment. '
                'Try the test pattern or another window.\n\n'
                'On Goggles 2 / Integra, leave More > DJI Virtual Flight and open it again before retrying.')
    if 'not found (closed' in text or 'was the window closed' in text:
        return ('Choose another window',
                'The selected window was closed, minimised or moved to another desktop. '
                'Open it again or pick another window, then press Start.')
    if any(s in text for s in ('no frames within', 'screen recording', 'tcc', 'screen & system audio')):
        return ('Allow screen recording',
                'Allow Goggles or Python in System Settings > Privacy & Security > '
                'Screen & System Audio Recording, then quit and reopen Goggles.')
    if 'no screen capture' in text or 'video capture ended' in text or 'video capture stalled' in text:
        return ('Could not capture video',
                'Try the test pattern or pick another screen or window. If the test pattern works, '
                'check Screen Recording permission for Goggles in System Settings.')
    if 'several goggles' in text or 'several dji devices' in text:
        return ('Choose one pair of goggles',
                'Disconnect the other DJI devices, then press Start again.')
    if 'not supported' in text or 'unknown dji model' in text:
        return ('Goggles not supported',
                'This connection supports Goggles 3, Goggles 2 and Integra. '
                'The connected device could not be matched to a supported model.')
    if any(s in text for s in ('goggles not found', 'never answered', 'usbgone', 'no device', 'usb access')):
        return ('Check the goggles connection',
                'Reconnect a data cable and switch the goggles on. For Goggles 2 / Integra on Mac, '
                'use USB-A to USB-C, with an adapter if needed, and open More > DJI Virtual Flight.')
    if code == 0:
        return 'Stream finished', 'Press Start when you want to send video again.'
    return ('Streaming stopped',
            'The video could not continue. Try again, or choose the test pattern to check the connection. '
            'Use Open log if you need diagnostic details.')
