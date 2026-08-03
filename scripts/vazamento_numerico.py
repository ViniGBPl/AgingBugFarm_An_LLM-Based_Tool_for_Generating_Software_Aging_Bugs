import os
import csv
import json
import time
import requests
from datasets import load_dataset

from scripts.validacao import validate_code_level_isolated

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
BASE_PATH = os.environ.get("BASE_PATH", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
MODEL_NAME = "deepseek-r1:7b"

BUG_TYPE = "numerical_drift"

# how many generation+validation attempts to spend on a SINGLE task_id
# before giving up on it and moving on to the next one in the dataset.
MAX_ATTEMPTS_PER_TASK = 5

# generation retry/timeout — never gives up an individual attempt because of
# a connection timeout, it just grows the timeout and tries again (avoids
# losing generations due to Ollama instability). Only gives up on the
# current attempt after MAX_TOTAL_GEN_TIME seconds total.
BASE_TIMEOUT = 600
TIMEOUT_INCREMENT = 300
MAX_TIMEOUT = 3600
MAX_TOTAL_GEN_TIME = 2700
RETRY_SLEEP = 5

PROMPT = """
You are an expert in Software Aging and Numerical Computing.
Modify the Python code below to introduce a subtle NUMERICAL DRIFT bug.

Strict Rules:
1. The code MUST continue to pass the original asserts — on the FIRST call,
   the output must be numerically equal (or differ by a negligible amount,
   well under 1e-6) to the original healthy code. The drift must NOT be
   visible yet on the first call.
2. Declare a module-level GLOBAL accumulator variable (e.g. `_drift_accumulator = 0.0`)
   that persists across calls.
3. Inside the ORIGINAL function, on EVERY call:
   a. Increment the global accumulator by a tiny floating-point amount using
      repeated addition instead of a direct multiplication (e.g. add 0.1 ten
      times instead of computing 0.1 * 10), so it slowly accumulates
      floating-point representation error.
   b. Add the current value of the global accumulator into the function's
      result in a way that is negligible on early calls but grows over many
      repeated calls (e.g. `result + _drift_accumulator` or incorporating it
      into an intermediate computation), instead of just returning the
      original result untouched.
4. Do NOT reset the accumulator inside the function. Do NOT use
   `random`, `time`, or any other non-deterministic source — the drift must
   come ONLY from accumulated floating-point error, so that repeated calls
   with the SAME input slowly diverge from the healthy output.
5. Do NOT raise exceptions and do NOT change the function's signature or
   return type.
6. Return ONLY the modified Python code enclosed in ```python tags, including
   the global accumulator declaration at the top of the module.

ORIGINAL CODE:
{code}
"""


def _extract_code(full_text: str) -> str:
    buggy_code = full_text.split("</think>")[-1].strip()
    if "```python" in buggy_code:
        buggy_code = buggy_code.split("```python")[1].split("```")[0].strip()
    elif "```" in buggy_code:
        buggy_code = buggy_code.split("```")[1].split("```")[0].strip()
    return buggy_code


def _generate_buggy_code(original_code: str, label: str = ""):
    """Generates one aging version via Ollama. Returns (buggy_code, num_tries)."""
    prompt = PROMPT.format(code=original_code)
    payload = {"model": MODEL_NAME, "prompt": prompt, "stream": False}

    attempt = 0
    timeout = BASE_TIMEOUT
    start_time = time.monotonic()
    while True:
        attempt += 1
        elapsed = time.monotonic() - start_time
        if elapsed > MAX_TOTAL_GEN_TIME:
            raise TimeoutError(
                f"gave up generating after {elapsed:.0f}s and {attempt - 1} "
                f"tries without a valid response from Ollama"
            )
        try:
            print(f"    [gen{label}] try {attempt} (timeout={timeout}s)...", flush=True)
            resp = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
            resp.raise_for_status()
            full_text = resp.json()["response"]
            code_out = _extract_code(full_text)
            if not code_out.strip():
                raise ValueError("model response came back empty after extracting the ```python block")
            return code_out, attempt
        except requests.exceptions.Timeout:
            print(f"    [gen{label}] timeout on try {attempt}, retrying (not skipping)...")
            timeout = min(timeout + TIMEOUT_INCREMENT, MAX_TIMEOUT)
        except requests.exceptions.ConnectionError as e:
            print(f"    [gen{label}] connection error ({e}), waiting {RETRY_SLEEP}s and retrying...")
            time.sleep(RETRY_SLEEP)
        except (KeyError, ValueError) as e:
            print(f"    [gen{label}] invalid response ({e}), retrying...")
            time.sleep(RETRY_SLEEP)


def _save_raw_code(raw_dir, global_attempt_num, code_str):
    """Saves the raw code to disk as soon as it comes out of the LLM, BEFORE
    validating it — if validation hangs or the process crashes afterwards,
    the generated code isn't lost and can be recovered/validated manually."""
    os.makedirs(raw_dir, exist_ok=True)
    path = os.path.join(raw_dir, f"raw_{global_attempt_num:04d}.py")
    with open(path, "w", encoding="utf-8") as f:
        f.write(code_str)
    return path


def _append_failure(failures_path, row):
    file_exists = os.path.exists(failures_path)
    with open(failures_path, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["task_id", "attempt", "reason"])
        if not file_exists:
            w.writeheader()
        w.writerow(row)


def generate_numerical_drift_benchmark(limit=10):
    """Walks the MBPP dataset (varied task_ids, like the original script),
    but each task_id only enters the benchmark if the generated code passes
    validation (comparison against the healthy code, within the
    numerical_drift tolerance, isolated in a subprocess with a timeout).
    Spends up to MAX_ATTEMPTS_PER_TASK tries per task_id before giving up on
    it and moving to the next one. Resumable: picks up where it left off if
    a JSON file already exists on disk."""
    output_dir = os.path.join(BASE_PATH, "tasks", "numerical_drift")
    raw_dir = os.path.join(output_dir, "raw_codes")
    os.makedirs(output_dir, exist_ok=True)
    output_path = os.path.join(output_dir, "mbpp_aging_benchmark.json")
    failures_path = os.path.join(output_dir, "task_failures.csv")

    print("--- Loading MBPP dataset for Numerical Drift ---")
    dataset = load_dataset("google-research-datasets/mbpp", "sanitized", split="test")

    if os.path.exists(output_path):
        with open(output_path, "r", encoding="utf-8") as f:
            aging_benchmark = json.load(f)
        print(f"--- Resuming from {len(aging_benchmark)} already valid problems ---")
    else:
        aging_benchmark = []

    processed_task_ids = {item["task_id"] for item in aging_benchmark}
    global_attempt_num = 0
    print(f"--- Starting generation with {MODEL_NAME} | target: {limit} valid examples ---")

    for example in dataset:
        if len(aging_benchmark) >= limit:
            break

        task_id = f"MBPP/{example['task_id']}"
        if task_id in processed_task_ids:
            continue

        entry_point = example["test_list"][0].split("(")[0].replace("assert ", "").strip()
        test_cases = example["test_list"]
        original_code = example["code"]

        print(f"[{len(aging_benchmark)+1}/{limit}] Processing {task_id}...")

        valid_code = None
        for local_attempt in range(1, MAX_ATTEMPTS_PER_TASK + 1):
            global_attempt_num += 1
            label = f" ({task_id} #{local_attempt}/{MAX_ATTEMPTS_PER_TASK})"

            try:
                buggy_code, n_tries = _generate_buggy_code(original_code, label=label)
            except Exception as e:
                print(f"  [ERROR] generation_error on {task_id}: {e}")
                _append_failure(failures_path, {"task_id": task_id, "attempt": local_attempt,
                                                 "reason": f"generation_error: {e}"})
                continue

            raw_path = _save_raw_code(raw_dir, global_attempt_num, buggy_code)
            print(f"    [saved to disk] {raw_path}")

            ok, reason = validate_code_level_isolated(
                BUG_TYPE, original_code, buggy_code, entry_point, test_cases,
            )

            if ok:
                valid_code = buggy_code
                break

            print(f"    [{task_id} #{local_attempt}] code_error: {reason}")
            _append_failure(failures_path, {"task_id": task_id, "attempt": local_attempt, "reason": reason})

        if valid_code is None:
            print(f"  [SKIP] {task_id} discarded after {MAX_ATTEMPTS_PER_TASK} failed attempts.")
            processed_task_ids.add(task_id)  # don't retry this task_id again on resume
            continue

        aging_benchmark.append({
            "task_id": task_id,
            "aging_type": BUG_TYPE,
            "original_code": original_code,
            "buggy_code": valid_code,
            "entry_point": entry_point,
            "test_cases": test_cases,
        })
        processed_task_ids.add(task_id)

        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(aging_benchmark, f, indent=4, ensure_ascii=False)

        print(f"  [OK] {task_id} validated and saved. ({len(aging_benchmark)}/{limit})")

    print(f"\n✅ Numerical Drift completed! File: {output_path}")