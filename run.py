"""Original TrueState portable solution. Apache-2.0; sample data is synthetic."""
import argparse
import csv
import hashlib
import json
import math
import statistics
import sys
from datetime import date, datetime, timezone
from pathlib import Path

SOLUTION_ID = 'forecasting'
SOLUTION_NAME = 'Forecast with a time-ordered holdout'

def number(value, field="value"):
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValueError(f"{field} must be a number") from None
    if not math.isfinite(result):
        raise ValueError(f"{field} must be finite")
    return result

def require(rows, fields):
    if not rows:
        raise ValueError("The input CSV has no observations")
    missing = set(fields) - set(rows[0])
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))

def read_rows(path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise ValueError("CSV headers must be present and unique")
        rows = list(reader)
        if any(None in row for row in rows):
            raise ValueError("A CSV row has more values than its header")
        return rows

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def linear(values):
    center = (len(values) - 1) / 2
    mean = statistics.mean(values)
    denominator = sum((i - center) ** 2 for i in range(len(values)))
    slope = sum((i - center) * (value - mean) for i, value in enumerate(values)) / denominator if denominator else 0.0
    return mean - slope * center, slope

def predict(method, values, horizon):
    if method == "linear_trend":
        intercept, slope = linear(values)
        return [intercept + slope * (len(values) + i) for i in range(horizon)]
    if method == "seasonal_naive":
        return [values[-7 + i % 7] for i in range(horizon)]
    return [values[-1]] * horizon

def analyze(rows):
    require(rows, ["date", "value"])
    observations = sorted((date.fromisoformat(row["date"]), number(row["value"])) for row in rows)
    if len(observations) < 21:
        raise ValueError("At least 21 daily observations are required")
    if any((b[0] - a[0]).days != 1 for a, b in zip(observations, observations[1:])):
        raise ValueError("Dates must be unique and consecutive daily observations")
    values = [value for _, value in observations]
    holdout = max(3, len(values) // 5)
    training, actual = values[:-holdout], values[-holdout:]
    forecasts = {name: predict(name, training, holdout) for name in ["linear_trend", "last_value", "seasonal_naive"]}
    scores = {name: math.sqrt(statistics.mean((x-y)**2 for x,y in zip(prediction, actual))) for name, prediction in forecasts.items()}
    selected = min(scores, key=scores.get)
    future = predict(selected, values, 7)
    from datetime import timedelta
    return {"method": "Chronological validation of three transparent daily forecasting baselines.", "metrics": {"training_rows": len(training), "holdout_rows": holdout, **{"rmse_" + name: value for name,value in scores.items()}}, "selected_method": selected, "validation": {"training_end": observations[-holdout-1][0].isoformat(), "holdout_start": observations[-holdout][0].isoformat(), "actual": actual, "predictions": forecasts}, "forecast": [{"date": (observations[-1][0]+timedelta(days=i+1)).isoformat(), "value": value} for i,value in enumerate(future)], "findings": [f"{selected} had the lowest validation RMSE ({scores[selected]:.4f}).", "The seven-day forecast refits that selected baseline using all supplied observations."], "limitations": ["The holdout is used to select a baseline, so it is validation evidence rather than an untouched final test.", "Weekly seasonality and regular daily sampling are assumptions; missing dates are rejected.", "No prediction intervals or resilience to regime changes are established."]}

def report(analysis):
    lines = ["# " + SOLUTION_NAME, "", analysis["method"], "", "## Calculated metrics", "", "| Metric | Value |", "| --- | ---: |"]
    for key, value in analysis.get("metrics", {}).items():
        shown = "Not available" if value is None else format(value, ".6g") if isinstance(value, float) else str(value)
        lines.append("| " + key.replace("_", " ") + " | " + shown + " |")
    lines += ["", "## Findings", ""]
    lines += ["- " + item for item in analysis.get("findings", [])]
    lines += ["", "## Assumptions and limitations", ""]
    lines += ["- " + item for item in analysis.get("limitations", [])]
    lines += ["", "Detailed values are in `analysis.json`. Input, source and output hashes are in `provenance.json`.", ""]
    return "\n".join(lines)

def execute(input_file, output_dir):
    input_file = Path(input_file).resolve()
    output_dir = Path(output_dir).resolve()
    destinations = [(output_dir / name).resolve() for name in ("analysis.json", "report.md", "provenance.json")]
    if input_file in destinations:
        raise ValueError("Choose an output directory that will not overwrite the input CSV")
    rows = read_rows(input_file)
    analysis = {"schema_version": 1, "solution_id": SOLUTION_ID, "input_rows": len(rows), **analyze(rows)}
    output_dir.mkdir(parents=True, exist_ok=True)
    analysis_file = output_dir / "analysis.json"
    analysis_file.write_text(json.dumps(analysis, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8")
    report_file = output_dir / "report.md"
    report_file.write_text(report(analysis), encoding="utf-8")
    root = Path(__file__).resolve().parent
    manifest_file = root / "manifest.json"
    manifest = json.loads(manifest_file.read_text())
    source_files = {name: sha(root / name) for name in ["manifest.json", *manifest["files"]]}
    provenance = {
        "schema_version": 1,
        "solution_id": SOLUTION_ID,
        "solution_version": manifest["version"],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version.split()[0],
        "data_origin": "bundled_synthetic" if input_file == root / "sample.csv" else "user_supplied_not_verified",
        "input": {"name": input_file.name, "sha256": sha(input_file), "rows": len(rows)},
        "source_files": source_files,
        "outputs": {"analysis.json": sha(analysis_file), "report.md": sha(report_file)},
        "upstream_git_commit": None,
        "notes": "Source bytes are hashed. No upstream Git commit or production validation is inferred.",
    }
    (output_dir / "provenance.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return analysis

def main():
    parser = argparse.ArgumentParser(description=SOLUTION_NAME)
    parser.add_argument("--input", type=Path, default=Path(__file__).with_name("sample.csv"))
    parser.add_argument("--output-dir", type=Path, default=Path("output"))
    args = parser.parse_args()
    try:
        analysis = execute(args.input, args.output_dir)
    except (OSError, ValueError, KeyError) as error:
        parser.exit(2, "Input or execution error: " + str(error) + "\n")
    print(json.dumps({"status": "completed", "solution_id": SOLUTION_ID, "metrics": analysis.get("metrics", {}), "output_directory": str(args.output_dir)}, allow_nan=False))

if __name__ == "__main__":
    main()
