"""Command-line entry point: python -m agingbugfarm.cli --bug-type memory_leak --n-bugs 5"""
import argparse, json, os, re, subprocess, sys

BUG_TYPES = ["memory_leak", "thread_leak", "file_leak", "numerical_drift"]


def run_pipeline(bug_type, n_bugs=10, n_tasks=None, task_id=None, seed=50, out_dir=None,
                 exact_attempts=False, dedupe=True, gen_model=None, embed_model=None, require_symptom=None):
    """Runs the LLM+RAG pipeline of one bug type in its own process and returns the exit code.

    exact_attempts=True makes exactly n_bugs calls to the LLM and keeps failures as failures
    (the protocol of the statistical validation); otherwise failed attempts are retried until
    n_bugs valid programs exist (up to 4x n_bugs attempts).
    require_symptom=True also discards candidates whose quick probe shows no aging symptom
    (off by default, as in the paper; default comes from $REQUIRE_SYMPTOM).
    """
    if bug_type not in BUG_TYPES:
        raise ValueError(f"unknown bug type: {bug_type}")
    gen_model = gen_model or os.environ.get("GEN_MODEL", "qwen3.6:27b")
    if require_symptom is None:
        require_symptom = os.environ.get("REQUIRE_SYMPTOM", "").strip().lower() in ("1", "true", "yes")
    # one output folder per configuration: the same configuration resumes an interrupted run,
    # a different one (model, seed, base method, number of bugs) never mixes with it
    tid = int(str(task_id).replace("MBPP/", "")) if task_id else None
    run_name = "_".join([bug_type, re.sub(r"[^A-Za-z0-9.]+", "-", gen_model), f"n{n_bugs}", f"seed{seed}"]
                        + ([f"mbpp{tid}"] if tid else []) + (["exact"] if exact_attempts else []) + (["symptom"] if require_symptom else []))
    params = {"n_bugs": n_bugs, "seed": seed, "run_name": run_name, "dedupe": dedupe,
              "max_attempts_factor": 1 if exact_attempts else 4,
              "gen_model": gen_model,
              "embed_model": embed_model or os.environ.get("EMBED_MODEL", "nomic-embed-text"),
              "out_dir": out_dir or os.path.join(os.getcwd(), "output")}
    if n_tasks:
        params["n_tasks"] = n_tasks
    if task_id:
        params["task_id"] = int(str(task_id).replace("MBPP/", ""))
    env = dict(os.environ, ABF_PARAMS=json.dumps(params), REQUIRE_SYMPTOM="true" if require_symptom else "false")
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
    ap.add_argument("--gen-model", default=None, help="Ollama generation model (default: $GEN_MODEL or qwen3.6:27b)")
    ap.add_argument("--require-symptom", action="store_true", default=None,
                    help="discard candidates whose quick probe shows no aging symptom (default: $REQUIRE_SYMPTOM, off)")
    ap.add_argument("--no-dedupe", action="store_true", help="keep candidates with a repeated normalized AST")
    a = ap.parse_args()
    types = BUG_TYPES if a.bug_type == "all" else [a.bug_type]
    code = 0
    for bt in types:
        code |= run_pipeline(bt, a.n_bugs, a.n_tasks, a.task_id, a.seed, a.out_dir, a.exact_attempts, not a.no_dedupe, a.gen_model,
                             require_symptom=a.require_symptom)
    sys.exit(code)


if __name__ == "__main__":
    main()
