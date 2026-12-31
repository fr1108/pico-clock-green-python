#!/bin/sh
# Builds firmware with the story model and all the box's code inside:
#
#     native/build.sh path/to/micropython [RPI_PICO2 | RPI_PICO2_W]
#
# Needs cmake, gcc-arm-none-eabi and an unpacked MicroPython 1.29 source release from
# https://micropython.org/download/. The result is out/ledbox-<board>.uf2.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
mp=$(cd "$1" && pwd)
board=${2:-RPI_PICO2}
build=/tmp/ledbox-build-$board
mkdir -p "$here/../out"

# Lets the box tell this firmware's own code from an update; see launcher.py.
tree=$(git -C "$here/.." rev-parse HEAD:ledbox)
[ -z "$(git -C "$here/.." status --porcelain -- ledbox)" ] || tree=
printf 'FIRMWARE = "%s"\nTREE = "%s"\n' "$(date -u +%Y%m%d%H%M%S)" "$tree" > "$here/ledbox_build.py"

make -C "$mp/mpy-cross" -j4
# The SDK would download and build picotool just to write the UF2; MicroPython has its
# own script for that.
cmake -S "$mp/ports/rp2" -B "$build" -DMICROPY_BOARD="$board" -DPICO_NO_PICOTOOL=1 \
    -DUSER_C_MODULES="$here/llm/micropython.cmake" -DMICROPY_FROZEN_MANIFEST="$here/manifest.py"
make -C "$build" -j4
python3 "$mp/tools/uf2conv.py" -f 0xe48bff59 -b 0x10000000 -c \
    -o "$here/../out/ledbox-$board.uf2" "$build/firmware.bin"
arm-none-eabi-size "$build/firmware.elf"
