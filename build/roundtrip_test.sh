#!/bin/bash
#
# CI test: the XML and YAML pipelines must produce the same database.
#
# Both `generate_db.sh` (from mem-*.xml) and `generate_db_yaml.sh` (from
# entries/*.yaml) write ``qawHaq.db`` and ``EXTRA`` at the repo root.
# If either drifts, the app's data becomes format-dependent. This test
# runs both and diffs a canonical SQL dump plus the EXTRA file, so any
# real divergence fails CI.

set -euo pipefail

cd "$(dirname "$0")/.."
SOURCE_DIR=$PWD
TMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/klingon-roundtrip.XXXXXXXX")
trap 'rm -rf "$TMP_DIR"' EXIT

dump_db() {
    # sqlite3 .dump output is deterministic for a fixed row order.
    # Both pipelines feed rows in `_id` order, so dumps must match byte-for-byte.
    sqlite3 "$1" .dump > "$2"
}

# The "up-to-date" shortcuts in both scripts skip regeneration when
# qawHaq.db is newer than the sources. Force a full build by deleting it.
rm -f "$SOURCE_DIR/qawHaq.db" "$SOURCE_DIR/EXTRA"

echo "==> Running XML pipeline (generate_db.sh)"
"$SOURCE_DIR/generate_db.sh" --noninteractive
cp "$SOURCE_DIR/qawHaq.db" "$TMP_DIR/xml.db"
dump_db "$SOURCE_DIR/qawHaq.db" "$TMP_DIR/xml.sql"
cp "$SOURCE_DIR/EXTRA" "$TMP_DIR/xml.EXTRA"

# Delete so the YAML pipeline doesn't skip via its mtime shortcut.
rm -f "$SOURCE_DIR/qawHaq.db" "$SOURCE_DIR/EXTRA"

echo "==> Running YAML pipeline (generate_db_yaml.sh)"
"$SOURCE_DIR/generate_db_yaml.sh" --noninteractive
cp "$SOURCE_DIR/qawHaq.db" "$TMP_DIR/yaml.db"
dump_db "$SOURCE_DIR/qawHaq.db" "$TMP_DIR/yaml.sql"
cp "$SOURCE_DIR/EXTRA" "$TMP_DIR/yaml.EXTRA"

echo "==> Comparing SQL dumps"
if ! diff -q "$TMP_DIR/xml.sql" "$TMP_DIR/yaml.sql" > /dev/null; then
    echo "FAIL: XML and YAML pipelines produced different databases" >&2
    echo >&2
    # Report per-row, per-column, from the databases themselves. Diffing the
    # raw SQL dump is unreadable: each INSERT holds every column for every
    # language on one multi-KB line, so a one-character change prints as a
    # wall of text.
    python3 - "$TMP_DIR/xml.db" "$TMP_DIR/yaml.db" >&2 <<'PY'
import difflib, sqlite3, sys

xml_db, yaml_db = sqlite3.connect(sys.argv[1]), sqlite3.connect(sys.argv[2])
cols = [r[1] for r in xml_db.execute("PRAGMA table_info(mem)")]

def rows(conn):
    return {r[0]: dict(zip(cols, r)) for r in conn.execute("SELECT * FROM mem")}

x_rows, y_rows = rows(xml_db), rows(yaml_db)

for i in sorted(x_rows.keys() - y_rows.keys()):
    print(f"Only in XML:  _id={i}  {x_rows[i].get('entry_name')!r}")
for i in sorted(y_rows.keys() - x_rows.keys()):
    print(f"Only in YAML: _id={i}  {y_rows[i].get('entry_name')!r}")

any_diff = False
for i in sorted(x_rows.keys() & y_rows.keys()):
    x, y = x_rows[i], y_rows[i]
    changed = [c for c in cols if x[c] != y[c]]
    if not changed:
        continue
    any_diff = True
    print(f"_id={i}  {x.get('entry_name')!r}")
    for c in changed:
        xv, yv = x[c], y[c]
        if isinstance(xv, str) and isinstance(yv, str) and (
            "\n" in xv or "\n" in yv or len(xv) > 120 or len(yv) > 120
        ):
            print(f"  {c}:")
            for line in difflib.unified_diff(
                xv.splitlines(), yv.splitlines(),
                fromfile="XML", tofile="YAML", lineterm="", n=1,
            ):
                print(f"    {line}")
        else:
            print(f"  {c}:  XML={xv!r}  YAML={yv!r}")

if not any_diff and not (x_rows.keys() ^ y_rows.keys()):
    print("(row contents match; the dumps differ in schema or row order)")
PY
    exit 1
fi

echo "==> Comparing EXTRA"
if ! diff -u "$TMP_DIR/xml.EXTRA" "$TMP_DIR/yaml.EXTRA"; then
    echo "FAIL: EXTRA differs between XML and YAML pipelines" >&2
    exit 1
fi

echo "==> Also checking build/renumber_yaml.py --check"
python3 "$SOURCE_DIR/build/renumber_yaml.py" --check

echo "PASS: XML and YAML pipelines produce identical output"
