"""Interactive menu of AgingBugFarm (LLM + RAG).

    docker compose run --rm benchmark
"""
import os
import sys

from agingbugfarm.cli import BUG_TYPES, run_pipeline
from export_csv import main as export_csv

BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(BASE_PATH, "output")

NAMES = {"memory_leak": "Memory Leak", "file_leak": "File Descriptor Leak",
         "numerical_drift": "Numerical Drift", "thread_leak": "Thread Leak"}
MENU = {"1": "memory_leak", "2": "file_leak", "3": "numerical_drift", "4": "thread_leak"}


def clear():
    os.system("cls" if os.name == "nt" else "clear")


def ask(prompt, default=None, cast=str, valid=None):
    while True:
        raw = input(f"{prompt}" + (f" (default: {default})" if default is not None else "") + ": ").strip()
        if raw == "" and default is not None:
            return default
        try:
            value = cast(raw)
        except ValueError:
            print("  Invalid value.")
            continue
        if valid is None or valid(value):
            return value
        print("  Invalid value.")


def ask_action():
    print("\nWhat do you want to do?")
    print("  [1] Generate bugs and export CSV")
    print("  [2] Only generate bugs")
    print("  [3] Only export CSV (from existing outputs)")
    return ask("Option", "1", valid=lambda v: v in ("1", "2", "3"))


def ask_bug_types():
    print("\nWhich types of bugs do you want to generate?")
    for k, bt in MENU.items():
        print(f"  [{k}] {NAMES[bt]}")
    print("  [5] All")
    choice = input("Option (e.g., 1 3): ").strip().split()
    if "5" in choice:
        return list(MENU.values())
    selected = [MENU[c] for c in choice if c in MENU]
    if not selected:
        print("No valid option selected.")
        sys.exit(1)
    return selected


def main():
    clear()
    print("=" * 60)
    print(" AgingBugFarm — software aging bug generator (LLM + RAG)")
    print("=" * 60)
    action = ask_action()
    if action == "3":
        export_csv(OUT_DIR)
        return

    selected = ask_bug_types()
    print("\nHow many aging bugs per bug type? (each one takes ~10-30 min on a GPU)")
    n_bugs = ask("Quantity", 10, int, lambda v: v > 0)
    print("\nBase methods: leave empty to sample MBPP methods (one per bug),")
    print("or type an MBPP id (e.g., 11) to generate all bugs from the same method.")
    task_id = ask("MBPP id", "", str) or None
    seed = ask("Random seed", 50, int)
    exact = ask("Make exactly N LLM attempts without replacing failures? [y/N]", "n").lower() == "y"
    sym_default = "y" if os.environ.get("REQUIRE_SYMPTOM", "").strip().lower() in ("1", "true", "yes") else "n"
    symptom = ask("Discard programs that show no aging symptom in a quick probe? [y/n]", sym_default).lower() == "y"

    print("\n" + "-" * 60)
    for bt in selected:
        print(f"  • {NAMES[bt]}: {n_bugs} bugs" + (f" from MBPP/{task_id}" if task_id else ""))
    print("-" * 60)
    if input("\nConfirm and start? [Y/n]: ").strip().lower() in ("n", "no"):
        print("Generation canceled.")
        return

    for bt in selected:
        print(f"\n{'=' * 60}\n  Generating: {NAMES[bt]}\n{'=' * 60}")
        run_pipeline(bt, n_bugs=n_bugs, task_id=task_id, seed=seed, out_dir=OUT_DIR, exact_attempts=exact,
                     require_symptom=symptom)

    print(f"\nGeneration completed. Outputs in: {OUT_DIR}")
    if action == "1":
        export_csv(OUT_DIR)


if __name__ == "__main__":
    main()
