"""Stages 5 and 6 of lane t1-b: probe errors that explain, frame-window statistics."""
import eyepiece_pc as ep_pc

AMF_STDERR = """ffmpeg version 7.1
[h264_amf @ 000001] DLL amfrt64.dll failed to open
[h264_amf @ 000001] CreateComponent failed
[vf#0:0 @ 000002] Error while filtering: Generic error
Error initializing output stream 0:0
Conversion failed!
Error: something fifth
Error opening output file -: Invalid argument
"""


def test_error_lines_keep_cause_and_last_line():
    out = ep_pc.error_lines(AMF_STDERR)
    assert any('amfrt64.dll failed to open' in ln for ln in out)
    assert out[-1] == 'Error opening output file -: Invalid argument'
    assert len(out) == 4


def test_error_lines_last_not_duplicated():
    assert ep_pc.error_lines('a\nboom error\n') == ['boom error']


def test_encoder_skipped_without_vendor_adapter():
    names = ['Intel(R) UHD Graphics']
    assert not ep_pc.encoder_possible('h264_nvenc', names)
    assert not ep_pc.encoder_possible('h264_amf', names)
    assert ep_pc.encoder_possible('h264_qsv', names)
    assert ep_pc.encoder_possible('libx264', names)
    assert ep_pc.encoder_possible('h264_nvenc', [])      # unknown adapters: do not skip
    assert ep_pc.encoder_possible('h264_nvenc', ['NVIDIA GeForce RTX 3070'])


def test_c2_vendor_by_pci_id_or_brand_name():
    """Train 1.6.9 C2 (A-20261210-0015): "Radeon RX 5500 XT" has no "AMD" in it; AMF was skipped for x264."""
    radeon = ['Radeon RX 5500 XT']                       # the exact name of the report
    assert ep_pc.encoder_possible('h264_amf', radeon)
    assert not ep_pc.encoder_possible('h264_nvenc', radeon)
    assert not ep_pc.encoder_possible('h264_qsv', radeon)
    assert ep_pc.encoder_possible('h264_nvenc', ['GeForce GTX 1060 6GB'])
    assert ep_pc.encoder_possible('h264_nvenc', ['Quadro P2000'])
    assert ep_pc.encoder_possible('h264_qsv', ['Arc(TM) A770 Graphics'])
    assert not ep_pc.encoder_possible('h264_amf', ['Arc(TM) A770 Graphics'])
    # the PCI vendor id decides when it is known, whatever the name says
    assert ep_pc.encoder_possible('h264_amf', [{'name': 'Display adapter', 'vendor_id': 0x1002}])
    assert ep_pc.encoder_possible('h264_nvenc', [{'name': 'Display adapter', 'vendor_id': 0x10DE}])
    assert ep_pc.encoder_possible('h264_qsv', [{'name': 'Display adapter', 'vendor_id': 0x8086}])
    assert not ep_pc.encoder_possible('h264_nvenc', [{'name': 'NVIDIA look-alike', 'vendor_id': 0x1002}])
    # an unknown adapter keeps the old result (skip the vendor encoders), an unknown id falls back to the name
    for unknown in (['Microsoft Basic Display Adapter'], [{'name': 'Microsoft Basic Display Adapter',
                                                          'vendor_id': 0x1414}], ['Parsec Virtual Display Adapter'],
                    ['Citrix Indirect Display Adapter'], [{'name': 'x', 'vendor_id': None}]):
        for enc in ('h264_nvenc', 'h264_amf', 'h264_qsv'):
            assert not ep_pc.encoder_possible(enc, unknown), (enc, unknown)
        assert ep_pc.encoder_possible('libx264', unknown)
    assert ep_pc.encoder_possible('h264_amf', [{'name': 'AMD Radeon(TM) Graphics', 'vendor_id': None}])


def test_c2_pci_vendor_id_from_the_device_id():
    import winpnp
    assert winpnp.pci_vendor_id('PCI\\VEN_1002&DEV_7340&SUBSYS_05131002&REV_C5') == 0x1002
    assert winpnp.pci_vendor_id('pci\\ven_10de&dev_2484') == 0x10DE
    assert winpnp.pci_vendor_id('ROOT\\BasicDisplay') is None
    assert winpnp.pci_vendor_id('PCI\\VEN_') is None
    assert winpnp.pci_vendor_id('PCI\\VEN_ZZZZ&DEV_1') is None
    assert winpnp.pci_vendor_id(None) is None


def test_frame_window_percentiles_and_expiry():
    w = ep_pc.FrameWindow(3.0)
    w.add(0.0, 0, 999_000)                     # old: 999 ms, leaves the window
    for i in range(100):
        w.add(10.0 + i * 0.01, 0, (i + 1) * 1000)   # 1..100 ms
    s = w.summary()
    assert s['lat_p50_ms'] == 51.0
    assert s['lat_p95_ms'] == 96.0
    assert abs(s['shown_fps'] - 100 / 3.0) < 1e-9
