"""The DJI Goggles N3 live-video patch (0002) must stay OFF the shared Goggles 3 receiver.

Regression guard for the leak lead 37 flagged (commit 6c7600b / d006549): the N3 swdec -> ION ->
VIDEO0 patch had been added to goggles-mods/patches/natartos-f51ba1d-fixes/, which build.sh applies
to the single shared receiver (goggles-mods/dist/eyepiece_bridge, used by every Goggles 3 install),
and the committed dist/ binary had been rebuilt with it. These tests pin the clean separation:
  - the default dist/ receiver is byte-for-byte the v1.6.7 release (e7bae1f7...);
  - the N3 0002 patch and the N3 binary live only in patches-n3/ and dist-n3/;
  - --experimental-n3-stream pushes the N3 binary from dist-n3/, never the shared dist/.
"""
import hashlib
import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODS = ROOT / "goggles-mods"
FIXES = MODS / "patches" / "natartos-f51ba1d-fixes"
N3FIXES = MODS / "patches-n3"
DIST = MODS / "dist"
DIST_N3 = MODS / "dist-n3"
DIST_N3_VIDEO0 = MODS / "dist-n3-video0"

# The receiver bytes the v1.6.7 release shipped (git show v1.6.7:goggles-mods/dist/SHA256SUMS.txt).
V167_BRIDGE_SHA = "e7bae1f726a9b5140e99f090fd8fd314b296929f9aafa56eeb7bb62ee9aebc43"
# The N3 (f51ba1d + 0001 + 0002) build koderkolyok verified on a real N3.
N3_BRIDGE_SHA = "b298f831cd203aa6daa395a63eaf4b6a45602c54f0b00b8322e5a6f2299550cc"
PATCH_0002 = "0002-eyepiece-add-swdec-ION-VIDEO0-scan-out-and-standalon.patch"


def _sha256(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def test_n3_0002_patch_is_not_in_the_shared_fixes_folder():
    names = {p.name for p in FIXES.glob("*.patch")}
    assert PATCH_0002 not in names, "the N3 0002 patch leaked back into the shared receiver patch set"
    # only the double-free fix is applied to the shared receiver
    assert names == {"0001-eyepiece-fix-a-double-free-in-the-EP_VIDEO-handler.patch"}, names


def test_n3_0002_patch_lives_in_patches_n3():
    assert (N3FIXES / PATCH_0002).is_file(), "the N3 0002 patch is missing from patches-n3/"


def test_default_dist_bridge_is_the_v167_bytes():
    # the shared Goggles 3 receiver, byte-for-byte equal to v1.6.7
    assert _sha256(DIST / "eyepiece_bridge") == V167_BRIDGE_SHA
    sums = (DIST / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert f"{V167_BRIDGE_SHA} *eyepiece_bridge" in sums
    assert N3_BRIDGE_SHA not in sums, "the N3 bridge hash is in the shared dist/ SHA256SUMS"


def test_n3_dist_bridge_is_the_0002_build():
    assert _sha256(DIST_N3 / "eyepiece_bridge") == N3_BRIDGE_SHA
    sums = (DIST_N3 / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert f"{N3_BRIDGE_SHA} *eyepiece_bridge" in sums


def test_build_script_has_a_separate_n3_path():
    script = (MODS / "build.sh").read_text(encoding="utf-8")
    assert "patches-n3" in script
    assert "dist-n3" in script
    assert "N3" in script


def test_n3_stream_uses_the_openn3display_receiver_not_the_shared_goggles3_bridge():
    # The N3 picture path is now OpenN3Display's standalone receiver (n3_video0_rx), bundled in its own
    # dist-n3-video0/ dir. The shared Goggles 3 receiver (dist/, pinned above) is never touched by it.
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "orchestrator"))
    import deploy_goggles3 as deploy
    import n3_video0
    assert hasattr(deploy, "DIST_N3_VIDEO0"), "deploy_goggles3 has no DIST_N3_VIDEO0"
    assert str(deploy.DIST_N3_VIDEO0).replace("\\", "/").endswith("goggles-mods/dist-n3-video0")
    src = inspect.getsource(n3_video0)
    assert "n3_video0_rx" in src
    assert "eyepiece_bridge" not in src, "the N3 picture path must not use the shared Goggles 3 bridge"


def test_openn3display_receiver_is_bundled_with_a_matching_sha256():
    rx = DIST_N3_VIDEO0 / "n3_video0_rx"
    assert rx.is_file(), "the OpenN3Display receiver is missing from the bundle"
    sums = (DIST_N3_VIDEO0 / "SHA256SUMS.txt").read_text(encoding="utf-8")
    assert f"{_sha256(rx)} *n3_video0_rx" in sums


# OpenN3Display v0.4.2 receiver: rebuilt from source byte for byte with NDK r26b (lane 181-n3, 18.12.2026).
N3_VIDEO0_RX_SHA = "e782bdf82ee717d8882f9449e1c7204262514e212f6c732b0b44a0d9e4f90689"
OPENN3DISPLAY_PIN = "a5dc3e0a7d5b23c7fd529337a36161dfc95c0b5a"


def test_n3_video0_receiver_has_its_source_and_build_script_next_to_it():
    # Release rule: we ship only binaries we built from source, with the sources and the license next to them.
    # dist-n3-video0/ holds the exact OpenN3Display sources (pinned in build.sh by SHA-256) and the build
    # script that rebuilds the committed receiver byte for byte; gate G6 lists the same bytes.
    import re
    build = (DIST_N3_VIDEO0 / "build.sh").read_text(encoding="utf-8")
    assert OPENN3DISPLAY_PIN in build
    assert f"EXPECT={N3_VIDEO0_RX_SHA}" in build
    assert "android-ndk-r26b" in build and "17453c61a59e848cffb8634f2c7b322417f1732e" in build
    assert "-O2 -Wall -Wextra -fPIE -pie -Wl,--export-dynamic n3_video0_rx.c" in build
    pins = dict((name, sha) for sha, name in re.findall(r"^([0-9a-f]{64})  (\S+)$", build, re.M))
    assert set(pins) == {"n3_video0_rx.c", "v0_link.h", "v0_rx_serve.h"}
    for name, sha in pins.items():
        assert _sha256(DIST_N3_VIDEO0 / "src" / name) == sha, name
    assert (DIST_N3_VIDEO0 / "LICENSE").read_text(encoding="utf-8").lstrip().startswith("GNU GENERAL PUBLIC LICENSE")
    assert _sha256(DIST_N3_VIDEO0 / "n3_video0_rx") == N3_VIDEO0_RX_SHA
    reviewed = (ROOT / "scripts" / "reviewed-binaries.txt").read_text(encoding="utf-8")
    assert f"{N3_VIDEO0_RX_SHA}  goggles-mods/dist-n3-video0/n3_video0_rx" in reviewed.splitlines()


def test_packaged_apps_carry_the_n3_video0_receiver_folder():
    # deploy_goggles3.DIST_N3_VIDEO0 is resolved with resource_path(): the frozen apps must bundle the folder
    # (receiver + LICENSE + src/ + build.sh), or --experimental-n3-stream finds no receiver.
    entry = "(os.path.join(ROOT, 'goggles-mods', 'dist-n3-video0'), 'goggles-mods/dist-n3-video0')"
    for spec in ("packaging/ShramkoGogglesLink-Setup.spec", "packaging/macos/ShramkoGogglesLink-mac.spec"):
        assert entry in (ROOT / spec).read_text(encoding="utf-8"), spec
