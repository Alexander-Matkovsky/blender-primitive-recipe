#!/bin/sh
# Run every test, three Blenders at a time. Stops with an error code if anything fails.
cd "$(dirname "$0")/.." || exit 1
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
logs=$(mktemp -d); failed=0; jobs=""
for part in "test_recipes_builder test_qa" "test_log_export_ui test_reference.SilhouetteTests test_reference.BadReferenceTests test_reference.FitBracketTests" "test_reference.FitHydrantTests"; do
  log="$logs/$(echo "$part" | tr ' ' '-').txt"
  # shellcheck disable=SC2086
  nice -n 5 "$BLENDER" -b --factory-startup --python-exit-code 1 -P tests/run_tests.py -- $part >"$log" 2>&1 &
  jobs="$jobs $!"
done
for job in $jobs; do wait "$job" || failed=1; done
grep -hE "^(test_.*(ok|FAIL|ERROR)$|Ran |FAIL|ERROR|OK)|Error" "$logs"/*.txt
if [ $failed -ne 0 ]; then echo "TESTS FAILED, full output in $logs"; exit 1; fi
rm -r "$logs"; echo "ALL TESTS PASSED"
