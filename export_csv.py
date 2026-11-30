"""Merges the per-bug-type outputs (output/<bug_type>/dataset_<bug_type>_pares.csv) into one CSV."""
import glob, os
import pandas as pd

BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))


def main(out_dir=None, csv_path=None):
    out_dir = out_dir or os.path.join(BASE_PATH, "output")
    csv_path = csv_path or os.path.join(BASE_PATH, "dataset_aging_benchmark.csv")
    files = sorted(glob.glob(os.path.join(out_dir, "*", "dataset_*_pares.csv")))
    if not files:
        print(f"No generated pairs found in {out_dir}")
        return None
    df = pd.concat([pd.read_csv(f) for f in files], ignore_index=True)
    df.to_csv(csv_path, index=False)
    print(f"{len(df)} rows ({int((df.label == 1).sum())} aging-injected, {int((df.label == 0).sum())} healthy) -> {csv_path}")
    print(df[df.label == 1].groupby("bug_type").size().to_string())
    return csv_path


if __name__ == "__main__":
    main()
