#!/usr/bin/env bash
# Release gate for pmtracker. Every check here has caught a real problem in one of our
# repos at some point, or it would not be here. Run it three times before a tag.
set -uo pipefail
cd "$(dirname "$0")/.."

fail() { echo "GATE FAILED: $*"; exit 1; }

echo "== check 1/6: editable install"
python3 -m pip install -q -e ".[dev]" || fail "install"

echo "== check 2/6: version consistency (pyproject vs module)"
pv=$(python3 - <<'PY'
import pathlib, re
try:
    import tomllib
    print(tomllib.loads(pathlib.Path("pyproject.toml").read_text())["project"]["version"])
except ModuleNotFoundError:                     # Python 3.9/3.10 have no tomllib
    text = pathlib.Path("pyproject.toml").read_text()
    print(re.search(r'(?m)^version\s*=\s*"([^"]+)"', text).group(1))
PY
)
mv=$(python3 -c "import pmtracker;print(pmtracker.__version__)")
[ "$pv" = "$mv" ] || { echo "pyproject says $pv, module says $mv"; fail "version drift"; }
echo "version $pv consistent"

echo "== check 3/6: test suite"
python3 -m pytest -q || fail "tests"

echo "== check 4/6: the CLI honours its documented exit codes"
tmp=$(mktemp -d)
printf '# PM\n\n## Action items\n\n- [ ] Add an alert for queue depth @ada due: 2026-11-05\n' > "$tmp/clean.md"
printf '# PM\n\n## Action items\n\n- [ ] Document the runbook\n' > "$tmp/unowned.md"
printf '# A\n\n## Action items\n\n- [ ] Add an alert for queue depth\n\n# B\n\n## Action items\n\n- [ ] Add an alert for queue depth on web-2\n' > "$tmp/repeat.md"
printf '# PM\n\nNo actions in this one.\n' > "$tmp/empty.md"
python3 -m pmtracker.cli parse "$tmp/clean.md" > /dev/null 2>&1
[ $? -eq 0 ] || { echo "expected exit 0 when actions are found"; fail "cli exit 0"; }
python3 -m pmtracker.cli parse "$tmp/empty.md" > /dev/null 2>&1
[ $? -eq 1 ] || { echo "expected exit 1 when there is nothing to track"; fail "cli exit 1"; }
python3 -m pmtracker.cli recurrence "$tmp/repeat.md" > /dev/null 2>&1
[ $? -eq 1 ] || { echo "expected exit 1 on a repeated promise"; fail "recurrence exit 1"; }
python3 -m pmtracker.cli recurrence "$tmp/clean.md" > /dev/null 2>&1
[ $? -eq 0 ] || { echo "expected exit 0 when nothing repeats"; fail "recurrence exit 0"; }
python3 -m pmtracker.cli plan "$tmp/unowned.md" --repo o/r > /dev/null 2>&1
[ $? -eq 1 ] || { echo "expected exit 1 on an unowned action"; fail "plan exit 1"; }
python3 -m pmtracker.cli parse "$tmp/nope.md" > /dev/null 2>&1
[ $? -eq 2 ] || { echo "expected exit 2 on a missing path"; fail "cli exit 2"; }
python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$tmp"
echo "exit codes 0 / 1 / 1 / 0 / 1 / 2 as documented"

echo "== check 5/6: README install name matches the distribution name"
pyname=$(grep -m1 -E '^name[[:space:]]*=' pyproject.toml | sed -E 's/.*"(.*)".*/\1/')
docname=$(grep -m1 -oE 'pipx install [A-Za-z0-9._-]+' README.md | awk '{print $3}')
echo "   pyproject=$pyname README=${docname:-<none>}"
[ "$pyname" = "$docname" ] || fail "README says install '${docname:-nothing}', package is '$pyname'"

echo "== check 6/6: the built wheel actually contains the package"
whl=$(mktemp -d)
python3 -m pip wheel . -w "$whl" --no-deps -q || fail "wheel build"
python3 - "$whl" <<'PY'
import glob, sys, zipfile
wheels = glob.glob(sys.argv[1] + "/*.whl")
if not wheels:
    sys.exit("no wheel was produced")
inside = [n for n in zipfile.ZipFile(wheels[0]).namelist()
          if n.startswith("pmtracker/") and n.endswith(".py")]
if len(inside) < 3:
    sys.exit("wheel has %d module file(s); the package is missing" % len(inside))
print("   wheel contains %d module file(s)" % len(inside))
PY
[ $? -eq 0 ] || fail "wheel is missing the package; an editable install hides this"

echo
echo "ALL CHECKS PASSED"
