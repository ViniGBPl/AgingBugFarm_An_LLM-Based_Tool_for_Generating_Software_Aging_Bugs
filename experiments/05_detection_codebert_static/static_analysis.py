"""Static analysis baseline (paper Section IV-E, Table "Static analysis results").

Runs Pylint, Flake8 (Pyflakes checks) and Bandit on every program of the aging evaluation dataset
and reports accuracy/precision/recall/F1 for the aging-bug class. Versions used in the paper:
Python 3.13, Pylint 4.1.3, Flake8 7.4.1, Bandit 1.9.4.

    pip install pylint==4.1.3 flake8==7.4.1 bandit==1.9.4 pandas
    python static_analysis.py ../../data/detection/aging_evaluation_dataset.csv
"""
import json, os, subprocess, sys, tempfile
import pandas as pd

RULES4 = "consider-using-with,global-statement,global-variable-not-assigned,dangerous-default-value"
CONFIGS = {
    "Pylint (all warnings and errors)": ["pylint", "--disable=all", "--enable=W,E", "--score=n"],
    "Pylint (four selected rules)": ["pylint", "--disable=all", f"--enable={RULES4}", "--score=n"],
    "Flake8 (Pyflakes checks)": ["flake8", "--select=F"],
    "Bandit (any finding)": ["bandit", "-q", "-f", "json"],
}


def flagged(cmd, path):
    p = subprocess.run(cmd + [path], capture_output=True, text=True)
    if cmd[0] == "bandit":
        try:
            return len(json.loads(p.stdout or "{}").get("results", [])) > 0
        except json.JSONDecodeError:
            return False
    lines = [l for l in p.stdout.splitlines() if l.strip() and not l.startswith("*****")]
    return len(lines) > 0


def main(csv_path):
    df = pd.read_csv(csv_path)
    rows = []
    with tempfile.TemporaryDirectory() as td:
        paths = []
        for i, code in enumerate(df.code):
            p = os.path.join(td, f"prog_{i:04d}.py")
            open(p, "w", encoding="utf-8").write(code)
            paths.append(p)
        for name, cmd in CONFIGS.items():
            pred = pd.Series([flagged(cmd, p) for p in paths])
            y = df.label == 1
            tp, fp = int((pred & y).sum()), int((pred & ~y).sum())
            fn, tn = int((~pred & y).sum()), int((~pred & ~y).sum())
            prec = tp / (tp + fp) if tp + fp else 0.0
            rec = tp / (tp + fn) if tp + fn else 0.0
            f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
            rows.append({"tool": name, "accuracy": (tp + tn) / len(df), "precision": prec, "recall": rec, "f1": f1,
                         "healthy_flagged": fp / (fp + tn)})
            print(rows[-1], flush=True)
    out = pd.DataFrame(rows)
    out.to_csv("static_analysis_results.csv", index=False)
    print(out.round(3).to_string(index=False))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.path.join("..", "..", "data", "detection", "aging_evaluation_dataset.csv"))
