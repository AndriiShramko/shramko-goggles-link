#!/usr/bin/env bash
# Build community.json from the checked-out main, validate it with gui.community.validate and print the git commands
# that publish it on the `update-feed` branch. It never commits and never pushes: the maintainer runs the printed lines.
#
#   tools/community/publish_feed.sh <feed worktree>     # a worktree of branch update-feed
#
# Make the worktree once:  git worktree add <dir> update-feed   (or: git worktree add --orphan -b update-feed <dir>)
# The program reads community.json from that branch (gui/jsapi.py COMMUNITY_FEED_URLS); the file is rebuilt weekly
# with today's date so the honor board shows the last 7 days.
set -euo pipefail
dest="${1:-}"
[ -n "$dest" ] && [ -d "$dest" ] || { echo "usage: $0 <feed worktree (branch update-feed)>" >&2; exit 2; }
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
py="${PYTHON:-python}"
today="$(date -u +%Y-%m-%d)"
out="$dest/community.json"
eco="$dest/ecosystem.json"
"$py" -X utf8 "$root/tools/community/build_feed.py" --date "$today" --out "$out"
"$py" -X utf8 "$root/tools/community/build_feed.py" --ecosystem-out "$eco"
"$py" -X utf8 - "$root" "$out" "$eco" <<'PYEOF'
import json, sys
sys.path.insert(0, sys.argv[1])
from gui import community as cm
from gui import ecosystem as eco
raw = open(sys.argv[2], 'rb').read()
data = json.loads(raw)
clean = cm.validate(data)
if clean != data:
    sys.exit('publish_feed: community.json does not survive gui.community.validate unchanged')
print('validated: %d people, generated %s, %d bytes' % (len(data['people']), data['generated'], len(raw)))
raw = open(sys.argv[3], 'rb').read()
data = json.loads(raw)
clean = eco.validate(data)
if clean != data:
    sys.exit('publish_feed: ecosystem.json does not survive gui.ecosystem.validate unchanged')
print('validated: %d projects, %d bytes' % (len(data['projects']), len(raw)))
PYEOF
cat <<EOF

Next (run yourself; nothing was committed or pushed):
  git -C "$dest" add community.json ecosystem.json
  git -C "$dest" commit -m "community feed $today"
  git -C "$dest" push origin update-feed
EOF
