#!/bin/sh
# Renders the WaveDrom sources in this directory to SVG (pip install wavedrom).
cd "$(dirname "$0")"
for j in *.json; do
  python3 -c "import wavedrom, sys; wavedrom.render(open(sys.argv[1]).read()).saveas(sys.argv[2])" "$j" "${j%.json}.svg"
done
