import os
import json
import csv

BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))

CATEGORIES = ["memory_leak", "file_leak", "numerical_drift", "thread_leak"]

def load_all_jsons():
    rows = []

    for category in CATEGORIES:
        json_path = os.path.join(BASE_PATH, "tasks", category, "mbpp_aging_benchmark.json")

        if not os.path.exists(json_path):
            print(f" {category}: file not found, skipping.")
            continue

        with open(json_path, "r", encoding="utf-8") as f:
            tasks = json.load(f)

        for task in tasks:
            task_id    = task["task_id"]           # e.g., MBPP/14
            aging_type = task["aging_type"]        # e.g., file_leak

            # Original code row (label 0)
            rows.append({
                "bug_type":   aging_type,
                "index":      f"{task_id}_original",
                "task_id":    task_id,
                "aging_type": aging_type,
                "code_type":  "original",
                "code":       task["original_code"],
                "label":      0,
            })

            # Buggy code row (label 1)
            rows.append({
                "bug_type":   aging_type,
                "index":      f"{task_id}_buggy",
                "task_id":    task_id,
                "aging_type": aging_type,
                "code_type":  "buggy",
                "code":       task["buggy_code"],
                "label":      1,
            })

        print(f" {category}: {len(tasks)} tasks loaded ({len(tasks) * 2} rows)")

    return rows

def save_csv(rows, output_path):
    fieldnames = ["bug_type", "index", "task_id", "aging_type", "code_type", "code", "label"]

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

def main():
    print("\n" + "=" * 55)
    print("   Converting JSONs → CSV")
    print("=" * 55 + "\n")

    rows = load_all_jsons()

    if not rows:
        print("\n No data found. Generate the benchmarks first.")
        return

    output_path = os.path.join(BASE_PATH, "dataset_aging_benchmark.csv")
    save_csv(rows, output_path)

    total_tasks = len(rows) // 2
    total_rows  = len(rows)

    print(f"\n CSV successfully generated!")
    print(f" File: {output_path}")
    print(f"Tasks:   {total_tasks}")
    print(f"Rows:    {total_rows} ({total_tasks} original + {total_tasks} buggy)")

if __name__ == "__main__":
    main()