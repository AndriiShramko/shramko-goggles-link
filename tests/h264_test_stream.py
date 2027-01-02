"""The H.264 a fake ffmpeg gives to an encoder test: since B-134 every test cuts its stream as a session does, so a
stand-in that ends with 0 but writes nothing is a failed encoder. Six pictures: a keyframe with SPS and PPS, five P."""
SC = b'\x00\x00\x00\x01'
AUD = SC + b'\x09\xf0'
KEY = SC + b'\x67\x64\x00\x28' + SC + b'\x68\xee\x3c\x80' + SC + b'\x65\x88\x84'
PICTURE = SC + b'\x41\x9a\x24'
WITH_AUD = AUD + KEY + (AUD + PICTURE) * 5
WITHOUT_AUD = KEY + PICTURE * 5
