#!/usr/bin/env bash
# Builds the document corpus, verifies every planned RAG problem against the running stack
# (n8n's PDF library + Docling with OCR off), and copies the files into lab/docs/ only if all checks pass.
set -euo pipefail
source "$(cd "$(dirname "$0")/.." && pwd)/scripts/lib.sh"

CORPUS="$LAB_ROOT/corpus"
OUT="$CORPUS/out"
IMAGE=rag-lab-corpus
FILES=(Mitarbeiterhandbuch_2025.pdf Mitarbeiterhandbuch_2022.pdf
       Reisekosten-Richtlinie_2025.pdf Reisekosten-Richtlinie_2023.pdf
       IT-Leitfaden_2025.pdf IT-Leitfaden_2021.pdf Projekt-Wissensdatenbank.xlsx)
# Published to lab/share/ (not lab/docs/, which workflow 01 indexes).
SHARE_FILES=(Mitarbeiter-Fakten.xlsx)

in_corpus() { docker run --rm --user "$(id -u):$(id -g)" -v "$CORPUS:/corpus" "$IMAGE" "$@"; }

section "Stack"
require_env
if [[ -z "$(compose ps -q --status running n8n)" ]] || ! docling_healthy; then
  die "The stack is not running (n8n and a healthy docling are needed). Start it with ./setup.sh, then re-run."
fi
pass "n8n running, docling healthy"

section "Build image"
docker build -q -t "$IMAGE" "$CORPUS/build" >/dev/null
pass "image $IMAGE"

section "Render"
rm -rf "$OUT"
mkdir -p "$OUT/extract"
in_corpus python build.py /corpus/src /corpus/out >/dev/null
for f in "${FILES[@]}" "${SHARE_FILES[@]}"; do [[ -s "$OUT/$f" ]] || die "build did not produce $f"; done
pass "$((${#FILES[@]} + ${#SHARE_FILES[@]})) files in corpus/out/"

section "Extract (n8n PDF library, Docling without OCR)"
script="$(cat "$CORPUS/build/extract-simple.mjs")"
for f in "${FILES[@]}"; do
  [[ "$f" == *.pdf ]] || continue
  compose exec -T n8n node --input-type=module -e "$script" < "$OUT/$f" > "$OUT/extract/$f.simple.json" \
    || die "simple extraction failed for $f"
  compose exec -T docling curl -sf -X POST http://localhost:5001/v1/convert/file \
    -F "files=@-;filename=$f" -F to_formats=md -F do_ocr=false < "$OUT/$f" > "$OUT/extract/$f.docling.json" \
    || die "Docling conversion failed for $f"
  pass "extracted $f"
done

section "Verify"
in_corpus python verify.py /corpus/out /corpus/golden-set.yaml /corpus/src/ueber-uns.md \
  || die "Verification failed - lab/docs/ left unchanged. Extractions are in corpus/out/extract/."

section "Publish"
# Copy into a temp dir on the same filesystem first, then mv each file: a failed copy leaves lab/docs/ untouched.
staging="$(mktemp -d "$LAB_ROOT/lab/.docs-staging.XXXXXX")"
trap 'rm -rf "$staging"' EXIT
for f in "${FILES[@]}"; do cp "$OUT/$f" "$staging/$f"; done
mkdir -p "$LAB_ROOT/lab/docs"
for f in "${FILES[@]}"; do mv -f "$staging/$f" "$LAB_ROOT/lab/docs/$f"; done
# Prune documents no longer in the corpus (e.g. after a rename), so a stale file cannot pollute the
# index. Only the built FILES and .gitkeep survive.
for existing in "$LAB_ROOT"/lab/docs/*; do
  [[ -f "$existing" ]] || continue   # skip subdirs and the no-match glob literal
  name="$(basename "$existing")"
  [[ "$name" == ".gitkeep" ]] && continue
  keep=""
  for f in "${FILES[@]}"; do [[ "$name" == "$f" ]] && keep=1 && break; done
  [[ -n "$keep" ]] || { rm -f "$existing"; echo "  pruned stale $name"; }
done
pass "copied ${#FILES[@]} files to lab/docs/"
mkdir -p "$LAB_ROOT/lab/share"
for f in "${SHARE_FILES[@]}"; do cp "$OUT/$f" "$LAB_ROOT/lab/share/$f"; done
pass "copied ${#SHARE_FILES[@]} file(s) to lab/share/"

# Runs on every build (after extraction), independent of whether lab/docs/ changed.
section "Workflow test fixtures"
FIX="$LAB_ROOT/workflows/tests/fixtures"
mkdir -p "$FIX"
compose exec -T n8n node --input-type=module -e "$(cat "$CORPUS/build/extract-sheet.mjs")" \
  < "$OUT/Projekt-Wissensdatenbank.xlsx" > "$FIX/Projekt-Wissensdatenbank.rows.json" \
  || die "sheet extraction failed"
docker run --rm --user "$(id -u):$(id -g)" -v "$CORPUS:/corpus" -v "$FIX:/fixtures" "$IMAGE" \
  python export_fixtures.py /corpus/out/extract /fixtures || die "fixture export failed"
pass "fixtures in workflows/tests/fixtures/"
