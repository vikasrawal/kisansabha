#!/bin/sh
# Upload everything in files/ as assets of the "documents" GitHub release.
# Existing assets with the same name are replaced. Usage: sh tools/upload_documents.sh [owner/repo]
set -eu
REPO="${1:-vikasrawal/vikasrawal.github.io}"
TAG=documents
cd "$(dirname "$0")/.."
if ! gh release view "$TAG" --repo "$REPO" >/dev/null 2>&1; then
  gh release create "$TAG" --repo "$REPO" --title "Documents" \
    --notes "PDFs and e-books linked from the website (as /files/<name>). Do not delete: the site links here."
fi
gh release upload "$TAG" files/* --repo "$REPO" --clobber
echo "uploaded $(ls files | wc -l) files to $REPO release '$TAG'"
