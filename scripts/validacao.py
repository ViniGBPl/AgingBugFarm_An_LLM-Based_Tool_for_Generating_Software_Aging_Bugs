"""
Source-code-level validation (Stage 1).

Runs the healthy function and the function with the injected bug (aging)
against the same MBPP test_cases and compares the outputs. Each validation
runs ISOLATED in a subprocess (multiprocessing, "fork" start method) with a
timeout — if the aging code hangs (e.g. thread_leak with an accidental
join(), file_leak with a blocking handle), the subprocess is simply killed
at the end. The OS reclaims everything that belongs to it (threads, file
descriptors) automatically, so that garbage never leaks into the main
process.

Reusable across all 4 bug types: pass the right `bug_type` and the output
comparison adjusts itself (numerical_drift uses a tolerance, the others
require an exact match).
"""

import multiprocessing as mp

try:
    mp.set_start_method("fork", force=True)
except RuntimeError:
    pass  # start method was already set earlier in this process, that's fine

VALIDATION_PROCESS_TIMEOUT = 20  # seconds, per code (all test_cases combined)
NUMERICAL_DRIFT_TOLERANCE = 1e-6


def parse_args(test_cases, entry_point):
    args_list = []
    for tc in test_cases:
        try:
            call_part = tc.split("assert ")[1].split("==")[0].strip()
            inner = call_part[len(entry_point) + 1: -1]
            args = eval(inner)
            if not isinstance(args, tuple):
                args = (args,)
        except Exception:
            args = ()
        args_list.append(args)
    return args_list


def load_function(code_str: str, entry_point: str):
    ns = {}
    try:
        exec(compile(code_str, "<string>", "exec"), ns)
    except Exception as e:
        return None, None, f"compile/exec error: {e}"
    fn = ns.get(entry_point)
    if fn is None:
        return None, None, f"entry_point '{entry_point}' not found in the generated code"
    return fn, ns, None


def _outputs_match(bug_type: str, healthy_val, aging_val) -> bool:
    # numerical_drift has a tolerance (a small drift already on the 1st call
    # is expected); the other types (memory_leak, file_leak, thread_leak)
    # require an exact output match.
    if bug_type == "numerical_drift":
        try:
            return abs(float(healthy_val) - float(aging_val)) <= NUMERICAL_DRIFT_TOLERANCE
        except Exception:
            return healthy_val == aging_val
    try:
        return healthy_val == aging_val
    except Exception:
        return False


def validate_code_level(bug_type, healthy_code, buggy_code, entry_point, test_cases):
    """Runs the healthy vs aging comparison. Should only be called FROM
    INSIDE the isolated subprocess (see validate_code_level_isolated) —
    never directly in the main process."""
    healthy_fn, healthy_ns, err = load_function(healthy_code, entry_point)
    if err:
        return False, f"healthy code failed to load (unexpected): {err}"

    buggy_fn, buggy_ns, err = load_function(buggy_code, entry_point)
    if err:
        return False, f"code_error: {err}"

    args_list = parse_args(test_cases, entry_point)
    if not args_list:
        return False, "code_error: could not extract arguments from test_cases"

    for i, args in enumerate(args_list):
        try:
            healthy_val = healthy_fn(*args)
        except Exception:
            continue  # failure in the healthy function itself = problem with the test_case, not the generated code

        try:
            aging_val = buggy_fn(*args)
        except Exception as e:
            return False, f"code_error: aging function raised an exception on test_case {i}: {e}"

        if not _outputs_match(bug_type, healthy_val, aging_val):
            return False, (
                f"code_error: divergent output on test_case {i} "
                f"(healthy={healthy_val!r}, aging={aging_val!r})"
            )

    return True, "ok"


def _validation_worker(bug_type, healthy_code, buggy_code, entry_point, test_cases, queue):
    """Runs entirely inside the child subprocess."""
    try:
        result = validate_code_level(bug_type, healthy_code, buggy_code, entry_point, test_cases)
        queue.put(result)
    except Exception as e:
        queue.put((False, f"code_error: unexpected exception in validation subprocess: {e}"))


def validate_code_level_isolated(bug_type, healthy_code, buggy_code, entry_point, test_cases,
                                  timeout=None):
    """Runs validate_code_level in an isolated subprocess (fork) with a
    timeout. If the aging code hangs, the subprocess is killed at the end
    and the leak dies together with it — it never survives beyond the
    subprocess that caused it."""
    if timeout is None:
        timeout = VALIDATION_PROCESS_TIMEOUT

    queue = mp.Queue()
    proc = mp.Process(
        target=_validation_worker,
        args=(bug_type, healthy_code, buggy_code, entry_point, test_cases, queue),
    )
    proc.start()
    proc.join(timeout)

    if proc.is_alive():
        proc.terminate()
        proc.join(5)
        if proc.is_alive():
            proc.kill()
            proc.join()
        return False, f"code_error: validation hung (timeout of {timeout}s in the subprocess) — process killed"

    try:
        ok, reason = queue.get_nowait()
        return ok, reason
    except Exception:
        return False, (
            f"code_error: validation subprocess exited without returning a result "
            f"(exitcode={proc.exitcode}) — possible crash/resource exhaustion"
        )