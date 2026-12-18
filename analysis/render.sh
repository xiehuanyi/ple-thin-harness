#!/bin/bash
# usage: analysis/render.sh <dir with *.html>   (needs google-chrome)
cd "$1"
for f in *.html; do
  w=$(grep -o "width:[0-9]*px;height:[0-9]*px" "$f" | head -1 | sed 's/width:\([0-9]*\)px;height:\([0-9]*\)px/\1,\2/')
  google-chrome --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 \
    --window-size="$w" --screenshot="${f%.html}.png" "file://$PWD/$f" >/dev/null 2>&1
done
