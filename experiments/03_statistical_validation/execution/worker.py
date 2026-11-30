"""Executa UMA versão (saudável ou com bug) N vezes com a mesma entrada e imprime um JSON com as métricas.
Uso: python worker.py <job.json>"""
import copy, json, math, os, sys, threading, time
import psutil

job = json.load(open(sys.argv[1]))
os.chdir(job["workdir"])                       # arquivos que o código criar ficam numa pasta própria
if job["bug_type"] == "thread_leak" and job.get("thread_stack_kb"):
    threading.stack_size(job["thread_stack_kb"] * 1024)
proc = psutil.Process()
try:                                            # sobe o limite de arquivos abertos até o máximo permitido
    import resource
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    resource.setrlimit(resource.RLIMIT_NOFILE, (min(hard, 65536), hard))
except Exception:
    pass
lim = job["limits"]

def load(code, entry):
    ns = {"__name__": "__exp__"}
    exec(compile(code, "<code>", "exec"), ns)
    return ns[entry]

def is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def snap():
    return {"rss_mb": proc.memory_info().rss / 2**20, "threads": proc.num_threads(), "fds": proc.num_fds()}

res = {"status": "ok", "iterations_done": 0, "failed_calls": 0, "first_error": None}
try:
    ref = load(job["healthy_code"], job["entry"])
    fn = load(job["code"], job["entry"]) if job["version"] == "aging" else ref
except Exception as e:
    res.update(status=f"load_error: {type(e).__name__}: {str(e)[:120]}")
    print("RESULT " + json.dumps(res)); sys.stdout.flush(); os._exit(0)

args = tuple(job["args"])
ref_out = ref(*copy.deepcopy(args))
start = snap()
res["start"] = start
trace = open(job["trace"], "w")
trace.write(json.dumps([0, round(start["rss_mb"], 2), start["threads"], start["fds"], 0.0, 0.0]) + "\n"); trace.flush()
n = job["iterations"]; step = max(1, n // job["samples"])
curve, err_first, err_last, abs_last = [], None, 0.0, 0.0
t0 = time.perf_counter()
for i in range(1, n + 1):
    try:
        out = fn(*copy.deepcopy(args))
    except Exception as e:
        out = None
        res["failed_calls"] += 1
        if res["first_error"] is None:
            res["first_error"] = f"it {i}: {type(e).__name__}: {str(e)[:100]}"
    if out is not None and is_num(out) and is_num(ref_out):
        err = abs(out - ref_out) / abs(ref_out) if abs(ref_out) > 1e-12 else abs(out - ref_out)
        if not math.isfinite(err): err = float("inf")
        if err_first is None: err_first = err
        err_last = err
        abs_last = abs(out - ref_out)
    res["iterations_done"] = i
    if i % step == 0 or i == n:
        try:
            s = snap()
        except OSError:                         # o processo esgotou os descritores: nem o psutil consegue abrir /proc
            res["status"] = "fd_exhausted"; break
        row = [i, round(s["rss_mb"], 2), s["threads"], s["fds"], err_last, abs_last]
        curve.append(row); trace.write(json.dumps(row) + "\n"); trace.flush()   # se o processo cair, o que já foi medido fica salvo
        if s["rss_mb"] > lim["max_rss_mb"]: res["status"] = "cap_ram"; break
        if s["threads"] > lim["max_threads"]: res["status"] = "cap_threads"; break
        if s["fds"] > lim["max_fds"]: res["status"] = "cap_fds"; break
        if time.perf_counter() - t0 > lim["time_s"]: res["status"] = "cap_time"; break
try:
    end = snap()
except OSError:
    end = {"rss_mb": curve[-1][1], "threads": curve[-1][2], "fds": curve[-1][3]} if curve else start
res.update(end=end, elapsed_s=round(time.perf_counter() - t0, 2),
           err_first=err_first or 0.0, err_last=err_last, abs_err_last=abs_last, curve=curve,
           out_type=type(ref_out).__name__)
print("RESULT " + json.dumps(res)); sys.stdout.flush()
os._exit(0)   # threads presas não deixam o processo terminar normalmente
