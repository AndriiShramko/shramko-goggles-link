"""The BT.709 of the copy chain (#202) reaches Goggles 3 only (lead 36, intake of #202).

Only Goggles 3 were measured (#199). The existing identification picks the path before any packet
(orchestrator/device_profiles.dispatch): zv902 takes the receiver path, whose ffmpeg command is
eyepiece_pc.encoder_command; Goggles 2 (zv900) and Integra (zv901) take the bridge path, whose command goggles-bridge's
engine builds and bridge_goggles2.bridge_command edits, and that path never imports eyepiece_pc. So:
- dispatch sends zv902 to 'receiver' and zv900 / zv901 to 'bridge';
- the bridge command of the window default is byte-identical to origin/main (BRIDGE_MAIN below was printed by
  origin/main bada7e7's bridge_command): BT.601 by goggles-bridge's own filter, no colour tags;
- bridge_goggles2 does not name eyepiece_pc, so a change of encoder_command cannot reach Integra or Goggles 2;
- the Goggles 3 command (copy chains) converts with BT.709, marks the frames and carries the three -color flags.
"""
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'orchestrator'))
sys.path.insert(0, str(ROOT / 'eyepiece-pc'))
sys.path.insert(0, str(ROOT))
import bridge_goggles2 as bridge  # noqa: E402
import device_profiles  # noqa: E402
import eyepiece_pc as ep_pc  # noqa: E402

BT709_WORDS = ('out_color_matrix=bt709', 'setparams', '-colorspace', '-color_primaries', '-color_trc', 'bt709')
TAGS = ['-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']

# goggles-bridge f153064 engine.encoder_command for the window default (ddagrab, NVENC, 100 fps, 32 Mbps), as pinned
# in test_bridge_161_f1.py
DDA = 'ddagrab=output_idx=0:framerate=100:draw_mouse=1'
FIT = ('hwdownload,format=bgra,scale=1920:1080:force_original_aspect_ratio=decrease:flags=fast_bilinear:'
       'out_color_matrix=bt601,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=nv12')
TAIL = ['-an', '-c:v', 'h264_nvenc', '-preset', 'p1', '-tune', 'ull', '-rc', 'cbr', '-zerolatency', '1', '-delay', '0',
        '-profile:v', 'high', '-b:v', '32000000', '-maxrate', '32000000', '-bufsize', '400000', '-bf', '0']
UPSTREAM = (['ffmpeg.exe', '-hide_banner', '-nostdin', '-loglevel', 'info', '-f', 'lavfi', '-i', DDA, '-vf', FIT] +
            TAIL + ['-g', '300', '-level:v', '5.1', '-flush_packets', '1', '-aud', '1', '-forced-idr', '1',
                    '-multipass', 'qres', '-intra-refresh', '1', '-single-slice-intra-refresh', '0',
                    '-force_key_frames', 'expr:not(mod(n,300))+lt(n,300)*not(mod(n,10))',
                    '-bsf:v', 'filter_units=remove_types=12', '-thread_queue_size', '1', '-f', 'avi', 'pipe:1'])
S100 = types.SimpleNamespace(windows=True, fps=100, bitrate_mbps=32, capture='ddagrab', encoder='nvenc')
BRIDGE_MAIN = (['ffmpeg.exe', '-hide_banner', '-nostdin', '-loglevel', 'info', '-filter_complex', DDA + ',' + FIT + '[v]',
                '-map', '[v]'] + TAIL +
               ['-g', '100', '-level:v', '5.1', '-flush_packets', '1', '-aud', '1', '-forced-idr', '1',
                '-multipass', 'qres', '-intra-refresh', '1', '-single-slice-intra-refresh', '0',
                '-force_key_frames', 'expr:lt(n,30)*not(mod(n,10))+eq(n,50)+eq(n,150)+not(mod(n,3000))',    # lane 187-small
                '-bsf:v', 'filter_units=remove_types=12', '-thread_queue_size', '1', '-f', 'avi', 'pipe:1'])


def test_the_existing_identification_sends_only_goggles_3_to_encoder_command():
    assert device_profiles.dispatch('zv902', 'zv902') == 'receiver'
    for code in ('zv900', 'zv901'):
        assert device_profiles.PROFILES[code].path == 'bridge'
        assert device_profiles.dispatch(code, code, experimental=True) == 'bridge'
        assert device_profiles.dispatch(code, code) == 'refused'


def test_integra_and_goggles_2_keep_the_command_of_main():
    cmd = bridge.bridge_command(list(UPSTREAM), S100)
    assert cmd == BRIDGE_MAIN
    assert not any(w in ' '.join(cmd) for w in BT709_WORDS), cmd
    assert bridge.bridge_command(list(UPSTREAM), S100, '160') == UPSTREAM


def test_the_bridge_path_does_not_use_encoder_command():
    source = (ROOT / 'orchestrator' / 'bridge_goggles2.py').read_text(encoding='utf-8')
    assert 'eyepiece_pc' not in source and 'eyepiece-pc' not in source


@pytest.mark.parametrize('capture,encoder', [('ddagrab', 'h264_nvenc'), ('ddagrab', 'h264_amf'),
                                             ('ddagrab', 'libx264'), ('gdigrab', 'libx264')])
def test_the_goggles_3_copy_chains_convert_with_bt709_and_say_so(capture, encoder):
    cmd = ep_pc.encoder_command('ffmpeg', 'desktop', 100, 40, 0, 1, encoder=encoder, capture=capture)
    graph = cmd[cmd.index('-filter_complex' if capture == 'ddagrab' else '-vf') + 1]
    assert ':out_color_matrix=bt709:out_range=limited,' in graph, graph
    assert 'format=nv12,setparams=color_primaries=bt709:color_trc=bt709' in graph, graph
    assert any(cmd[i:i + len(TAGS)] == TAGS for i in range(len(cmd))), cmd
