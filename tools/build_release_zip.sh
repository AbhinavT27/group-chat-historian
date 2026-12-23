#!/usr/bin/env bash
# Build download/group-chat-historian.zip for the Claude app upload.
# The folder inside must be named exactly "group-chat-historian" (= the skill name).
set -euo pipefail
cd "$(dirname "$0")/.."
rm -rf dist download/group-chat-historian.zip && mkdir -p dist/stage/group-chat-historian download
cp -r SKILL.md LICENSE README.md references scripts samples dist/stage/group-chat-historian/
find dist/stage -name '__pycache__' -prune -exec rm -rf {} +
(cd dist/stage && zip -qr ../../download/group-chat-historian.zip group-chat-historian)
rm -rf dist
echo "built download/group-chat-historian.zip"
