#!/bin/sh
# Run from the project root. Keep each replay separate from the review database.
set -eu
project=$(pwd -P)
python="$project/.venv/bin/python"
sources="$project/reference material"
mkdir -p work
run=$(mktemp -d "$project/work/baseline-5fdbb90.XXXXXX")
echo "Replay directory: $run"
git archive --output="$run/baseline.tar" 5fdbb907ee6bfbdaf9a43a4a65563af813a0261f src
tar -xf "$run/baseline.tar" -C "$run"
cd "$run"
export PYTHONPATH="$run/src"
db="$run/replay.sqlite"
"$python" -m nh753b ingest --input "$sources" --db "$db" > ingest.json
"$python" -m nh753b tcs --input "$sources/Typical Cross Sections/TCS Schedule NH-753B (02-09-2026).pdf" --root "$sources" --db "$db" > tcs.json
for audit in schedules anchors drawings bridge-spans slip-roads bus-shelters cost-labels citations
do
    "$python" -m nh753b "$audit" --root "$sources" --db "$db" > "$audit.json"
done
"$python" "$project/evaluation/score_baseline.py" "$db" > score.json
cat score.json
