#!/bin/sh
# Build the project page into build/site (gitignored). The Pages workflow runs the same script.
# Preview: sh site/build.sh && python3 -m http.server --directory build/site 8000
set -eu
cd "$(dirname "$0")/.."
out=build/site

rm -rf "$out"
mkdir -p "$out/figures"
cp site/index.html site/style.css site/site.js site/room3d.js site/room3d-rerun.js "$out/"
cp -R site/room site/rerun "$out/" # the room in 3D and the Rerun viewer, each with its own licence

# The plots are kept once, in docs/figures. Copy only those the page uses; a missing one stops the build.
grep -o 'figures/[A-Za-z0-9_-]*\.png' site/index.html | sort -u | while read -r figure; do
  cp "docs/$figure" "$out/figures/"
done

# Every link into the repository must point to a file or folder that exists in this checkout.
missing=0
for path in $(grep -oE 'scene-graph-c/(blob|tree)/HEAD/[^"#]+' site/index.html | sed -E 's#^scene-graph-c/(blob|tree)/HEAD/##' | sort -u); do
  if [ ! -e "$path" ]; then
    echo "site/index.html links to a missing path: $path" >&2
    missing=1
  fi
done
[ "$missing" -eq 0 ] || exit 1
echo "Built $out"
