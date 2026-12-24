#!/bin/sh
# sh build.sh <main|wireless|controller> [output folder]: <product>-viewer.html, by default in output/<product>/3d.
# Needs kicad-cli, uv and Node.js.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
PRODUCT=${1:-}
case $PRODUCT:$#:${2:-} in
  *.html) echo "build.sh takes an output folder, not a page" >&2; exit 2 ;;
  main:[12]:*|wireless:[12]:*|controller:[12]:*) OUT=${2:-$ROOT/output/$PRODUCT/3d} ;;
  *) echo "usage: sh build.sh <main|wireless|controller> [output folder]" >&2; exit 2 ;;
esac
[ -d "$HERE/node_modules" ] || npm ci --prefix "$HERE" --no-audit --no-fund
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
export PYTHONPATH="$ROOT/device/$PRODUCT/3d:$HERE:$HERE/$PRODUCT"
if [ "$PRODUCT" != wireless ]; then
  uv run --python 3.12 --with cadquery==2.8.0 --with numpy python "$HERE/$PRODUCT/model.py" "$WORK/model.glb"
else
  uv run --python 3.12 --with cadquery==2.8.0 --with python-fcl==0.7.0.11 --with numpy \
    python "$HERE/wireless/model.py" "$WORK/model.glb"
fi
mkdir -p "$OUT"
node "$HERE/bundle.cjs" "$PRODUCT" "$WORK/model.glb" "$OUT/$PRODUCT-viewer.html"
echo "$OUT/$PRODUCT-viewer.html"
