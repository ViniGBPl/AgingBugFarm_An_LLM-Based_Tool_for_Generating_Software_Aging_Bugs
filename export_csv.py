"""Consolidates the generated outputs into CSV files (paper Section III-F).

- output/dataset_aging_benchmark.csv : one row per aging-injected method, built from the JSON records
  (method id, original code, aging-injected code, bug type, explanation, expected aging effect, metadata).
- output/dataset_aging_pairs.csv     : healthy/aging pairs (label 0/1), the format used for detection.
"""
import glob, json, os
import pandas as pd

BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))
COLUMNS = ["record_id", "method_id", "entry_point", "bug_type", "original_code", "aging_code", "explanation",
           "expected_aging_effect", "pattern_ids", "directives", "attempt", "gen_time_s", "model", "seed"]


def main(out_dir=None, csv_path=None):
    out_dir = out_dir or os.path.join(BASE_PATH, "output")
    csv_path = csv_path or os.path.join(out_dir, "dataset_aging_benchmark.csv")
    records = []
    for f in sorted(glob.glob(os.path.join(out_dir, "*", "records", "*.json"))):
        r = json.load(open(f, encoding="utf-8"))
        r["pattern_ids"] = "|".join(r.get("pattern_ids") or [])
        r["directives"] = json.dumps(r.get("directives"), ensure_ascii=False) if r.get("directives") else ""
        records.append(r)
    if not records:
        print(f"No JSON records found in {out_dir}/*/records")
        return None
    df = pd.DataFrame(records).reindex(columns=COLUMNS)
    df.to_csv(csv_path, index=False)
    print(f"{len(df)} aging-injected methods -> {csv_path}")
    print(df.groupby("bug_type").size().to_string())

    pairs = sorted(glob.glob(os.path.join(out_dir, "*", "dataset_*_pares.csv")))
    if pairs:
        pairs_path = os.path.join(os.path.dirname(csv_path), "dataset_aging_pairs.csv")
        pd.concat([pd.read_csv(f) for f in pairs], ignore_index=True).to_csv(pairs_path, index=False)
        print(f"healthy/aging pairs -> {pairs_path}")
    return csv_path


if __name__ == "__main__":
    main()
