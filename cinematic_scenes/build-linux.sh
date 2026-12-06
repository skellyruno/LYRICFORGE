#!/bin/sh
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
output=${1:-"$here/scene-renderer"}
cc -std=c11 -Wall -Wextra -Werror -O2 "$here/renderer.c" -o "$output" -l:libEGL.so.1 -l:libGL.so.1
printf 'Set SKELL_SCENE_RENDERER=%s before starting Motion.\n' "$output"
