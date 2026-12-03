#!/bin/sh
# Fetch the pinned llama.cpp commit (ggml/src and ggml/include only) for
# `make test-upstream`. Goes outside the repo. Usage: fetch-upstream.sh [dir]
set -eu
COMMIT=9a278b02b83d476d7c9758c8c91e32392f896e66
DIR=${1:-/home/user/build/trit5/upstream/llama.cpp}
if [ ! -d "$DIR/.git" ]; then
    mkdir -p "$DIR"
    git -C "$DIR" init -q
    git -C "$DIR" remote add origin https://github.com/ggml-org/llama.cpp
    git -C "$DIR" sparse-checkout set ggml/src ggml/include
fi
if [ "$(git -C "$DIR" rev-parse -q --verify HEAD 2>/dev/null || true)" != "$COMMIT" ]; then
    git -C "$DIR" fetch -q --depth 1 --filter=blob:none origin "$COMMIT"
    git -C "$DIR" checkout -q FETCH_HEAD
fi
git -C "$DIR" sparse-checkout set ggml/src ggml/include
echo "llama.cpp at $(git -C "$DIR" rev-parse HEAD) in $DIR"
