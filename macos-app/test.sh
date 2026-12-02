#!/bin/bash
# Device-free checks for the macOS app: a warnings-as-errors ARM64 type check of every app source,
# the Simulation fixture's Python syntax, and the headless session/supervisor harness.
# Outputs go to the ignored work/macos folder unless SHRAMKO_APP_TEST_DIR is set.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd -P)"
out="${SHRAMKO_APP_TEST_DIR:-$root/work/macos}"
mkdir -p "$out/cache" "$out/tmp"
export TMPDIR="$out/tmp/"
app="$root/macos-app"
core=("$app/Backend.swift" "$app/SessionRequest.swift" "$app/SimulationBackend.swift" "$app/Session.swift")
flags=(-target arm64-apple-macos14.0 -module-cache-path "$out/cache" -warnings-as-errors)

swiftc --version
python3 --version
for script in "$app/simulated-backend.py" "$app/supervisor-fixture.py" "$app/test-supervisor-lifetime.py"; do
    python3 -c 'import ast, sys; ast.parse(open(sys.argv[1]).read(), sys.argv[1])' "$script"
done
swiftc -typecheck "${flags[@]}" "${core[@]}" "$app/LensLink.swift" "$app/DemoView.swift"
swiftc -O "${flags[@]}" "${core[@]}" "$app/smoke.swift" -o "$out/gui-smoke"
cd "$root"
PYTHONDONTWRITEBYTECODE=1 "$out/gui-smoke"
python3 "$app/test-supervisor-lifetime.py" "$out/gui-smoke"
