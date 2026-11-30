"""Command-line entry point: python -m agingbugfarm.cli --bug-type memory_leak --n-bugs 5"""
import argparse, json, os, subprocess, sys

BUG_TYPES = ["memory_leak", "thread_leak", "file_leak", "numerical_drift"]


def run_pipeline(bug_type, n_bugs=10, n_tasks=None, task_id=None, seed=50, out_dir=None,
                 exact_attempts=False, dedupe=True, gen_model="qwen3.6:27b", embed_model="nomic-embed-text"):
    """Runs the LLM+RAG pipeline of one bug type in its own process and returns the exit code.

    exact_attempts=True makes exactly n_bugs calls to the LLM and keeps failures as failures
    (the protocol of the statistical validation); otherwise failed attempts are retried until
    n_bugs valid programs exist (up to 4x n_bugs attempts).
    """
    if bug_type not in BUG_TYPES:
        raise ValueError(f"unknown bug type: {bug_type}")
    params = {"n_bugs": n_bugs, "seed": seed, "run_name": bug_type, "dedupe": dedupe,
              "max_attempts_factor": 1 if exact_attempts else 4,
              "gen_model": gen_model, "embed_model": embed_model,
              "out_dir": out_dir or os.path.join(os.getcwd(), "output")}
    if n_tasks:
        params["n_tasks"] = n_tasks
    if task_id:
        params["task_id"] = int(str(task_id).replace("MBPP/", ""))
    env = dict(os.environ, ABF_PARAMS=json.dumps(params))
    return subprocess.call([sys.executable, "-m", f"agingbugfarm.pipelines.{bug_type}"], env=env)


def main():
    ap = argparse.ArgumentParser(description="AgingBugFarm: generate software aging bugs with an LLM + RAG")
    ap.add_argument("--bug-type", choices=BUG_TYPES + ["all"], required=True)
    ap.add_argument("--n-bugs", type=int, default=10, help="aging bugs to generate per bug type")
    ap.add_argument("--n-tasks", type=int, default=None, help="number of MBPP base methods (default: one per bug)")
    ap.add_argument("--task-id", default=None, help="fixed MBPP base method, e.g. 11 or MBPP/11")
    ap.add_argument("--seed", type=int, default=50)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--exact-attempts", action="store_true",
                    help="make exactly --n-bugs LLM calls and do not replace failures (statistical protocol)")
    ap.add_argument("--no-dedupe", action="store_true", help="keep candidates with a repeated normalized AST")
    a = ap.parse_args()
    types = BUG_TYPES if a.bug_type == "all" else [a.bug_type]
    code = 0
    for bt in types:
        code |= run_pipeline(bt, a.n_bugs, a.n_tasks, a.task_id, a.seed, a.out_dir, a.exact_attempts, not a.no_dedupe)
    sys.exit(code)


if __name__ == "__main__":
    main()
