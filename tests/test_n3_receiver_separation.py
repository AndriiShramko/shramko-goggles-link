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


def test_n3_stream_pushes_the_bridge_from_dist_n3_not_the_shared_dist():
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / "orchestrator"))
    import deploy_goggles3 as deploy
    import shramko_goggles_link as sl
    assert hasattr(deploy, "DIST_N3"), "deploy_goggles3 has no DIST_N3"
    assert str(deploy.DIST_N3).replace("\\", "/").endswith("goggles-mods/dist-n3")
    src = inspect.getsource(sl.n3_video)
    assert "DIST_N3 / 'eyepiece_bridge'" in src, "n3_video must push the bridge from dist-n3/"
    assert "DIST / 'eyepiece_bridge'" not in src, "n3_video must not push the shared dist/ bridge"
