import os
import sys
import importlib
from json_to_csv import main as export_csv

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))

BUG_TYPES = {
    "1": ("Memory Leak",      "scripts.vazamento_memoria",   "generate_memory_leak_benchmark"),
    "2": ("File Leak",        "scripts.vazamento_arquivo",   "generate_file_leak_benchmark"),
    "3": ("Numerical Drift",  "scripts.vazamento_numerico",  "generate_numerical_drift_benchmark"),
    "4": ("Thread Leak",      "scripts.vazamento_thread",    "generate_thread_leak_benchmark"),
}

def clear():
    os.system("cls" if os.name == "nt" else "clear")

def print_header():
    print("=" * 55)
    print(" Aging Benchmark — Bug Generator")
    print("=" * 55)

def ask_action():
    print("\nWhat do you want to do?")
    print("  [1] Generate bugs and export CSV")
    print("  [2] Only generate bugs (JSON)")
    print("  [3] Only export CSV (from existing JSONs)")
    print()
    while True:
        choice = input("Option: ").strip()
        if choice in ("1", "2", "3"):
            return choice
        print("  Please enter 1, 2, or 3.")

def ask_bug_types():
    print("\nWhich types of bugs do you want to generate?")
    print("  [1] Memory Leak")
    print("  [2] File Leak")
    print("  [3] Numerical Drift")
    print("  [4] Thread Leak")
    print("  [5] All")
    print()

    choice = input("Option (e.g., 1 3 5): ").strip()

    if "5" in choice:
        return list(BUG_TYPES.keys())

    selected = [c for c in choice.split() if c in BUG_TYPES]
    if not selected:
        print("\n No valid option selected.")
        sys.exit(1)

    return selected

def ask_limit():
    print("\nHow many examples do you want to generate per bug type?")
    print("More examples = more generation time")
    print("Recommended for testing: 5 to 10")
    print("For a complete benchmark: 30+")
    print()

    while True:
        raw = input("Quantity (default: 10): ").strip()
        if raw == "":
            return 10
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
        print("Please enter a positive integer.")

def confirm(selected_keys, limit):
    print("\n" + "-" * 55)
    print("Summary of what will be generated:")
    for k in selected_keys:
        name, _, _ = BUG_TYPES[k]
        print(f"  • {name}: {limit} examples")
    print("-" * 55)
    answer = input("\nConfirm and start? [y/N]: ").strip().lower()
    return answer == "y"

def run_generator(module_path, func_name, limit):
    try:
        mod = importlib.import_module(module_path)
        func = getattr(mod, func_name)
        func(limit=limit)
    except Exception as e:
        print(f"\n Error executing {module_path}: {e}")

def main():
    clear()
    print_header()

    action = ask_action()

    # Only export CSV
    if action == "3":
        export_csv()
        return

    # Generate bugs (with or without CSV afterwards)
    selected_keys = ask_bug_types()
    limit = ask_limit()

    if not confirm(selected_keys, limit):
        print("\nGeneration canceled.")
        sys.exit(0)

    print("\n Starting generation...\n")

    for k in selected_keys:
        name, module_path, func_name = BUG_TYPES[k]
        print(f"\n{'='*55}")
        print(f"  Generating: {name}")
        print(f"{'='*55}")
        run_generator(module_path, func_name, limit)

    print("\n Generation completed!")
    print(f"   JSONs saved in: {os.path.join(BASE_PATH, 'tasks')}")

    # Export CSV as well
    if action == "1":
        export_csv()

if __name__ == "__main__":
    main()