"""Analog FPV module (Goggles Link #298): the analog function as one separate package.

The program-facing boundary is ``analog.panel`` -- ``AnalogApi`` (the jsapi ``analog`` namespace) and
``pc_screen_gate()``; the rest of the program reaches analog only through those. ``analog.channel``
fetches and verifies the signed channel and checks the version package; ``analog.runner`` runs one verb
of a checked package in the program's own hidden ``--analog-run`` mode.

This ``__init__`` stays thin on purpose: the hidden ``--analog-run`` child process imports
``analog.runner`` (and with it ``analog.channel``) without loading the panel or ``gui.jsapi``.
"""
