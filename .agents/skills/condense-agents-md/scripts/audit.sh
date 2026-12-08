#!/usr/bin/env bash
# audit.sh — Show section sizes for an AGENTS.md file
# Usage: bash audit.sh [path/to/AGENTS.md]
#
# Prints each heading (## or ###), its line and byte span, and the totals
# against root's line and byte budgets (notes/agents-md-structure.md).
# Highlights sections over a configurable per-section warning threshold.

TARGET_FILE="${1:-AGENTS.md}"
TARGET_TOTAL=400
TARGET_BYTES=35200   # 400 lines x the 88-character MD013 width
WARN_SECTION=40   # warn when a single section exceeds this many lines

if [[ ! -f "$TARGET_FILE" ]]; then
  echo "ERROR: '$TARGET_FILE' not found" >&2
  exit 1
fi

LC_ALL=C awk -v target="$TARGET_TOTAL" -v target_bytes="$TARGET_BYTES" -v warn="$WARN_SECTION" '
BEGIN {
  section = "(preamble)"
  start = 1
  total = 0
  count = 0
  bytes = 0
  total_bytes = 0
}

/^## / || /^### / {
  lines = NR - start
  total += lines
  flag = (lines > warn) ? " ⚠" : ""
  printf "  %4d lines  %6d bytes  %s%s\n", lines, bytes, section, flag
  total_bytes += bytes
  bytes = 0
  section = $0
  start = NR
  count++
}

{ bytes += length($0) + 1 }

END {
  lines = NR - start + 1
  total += lines
  flag = (lines > warn) ? " ⚠" : ""
  printf "  %4d lines  %6d bytes  %s%s\n", lines, bytes, section, flag
  total_bytes += bytes
  printf "\n"
  printf "Total: %d lines  (target ≤ %d, excess: %d)\n", total, target, (total > target ? total - target : 0)
  printf "Total: %d bytes  (target ≤ %d, excess: %d)\n", total_bytes, target_bytes, (total_bytes > target_bytes ? total_bytes - target_bytes : 0)
}
' "$TARGET_FILE"
