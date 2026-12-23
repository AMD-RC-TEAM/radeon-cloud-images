#!/bin/bash
set -eu
cd "$(dirname "$0")"
src=${1:-/workspace/llama.cpp-master}
bin=${2:-/workspace/build/bin}
g++ -O3 -std=c++17 -fPIC -shared bridge.cpp -I"$src/include" -I"$src/ggml/include" \
    -L"$bin" -lllama -Wl,-rpath,'$ORIGIN/lib' -o librcq4.so
mkdir -p lib
cp -a "$bin"/libggml*.so* "$bin"/libllama.so* lib/
