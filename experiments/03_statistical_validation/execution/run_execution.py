"""Statistical validation (paper Section IV-C), script version of statistical_execution.ipynb.

Runs the healthy method 50 times and each code-valid generation once (50,000 calls; 5,000 for file
descriptor leak), then computes the generation/execution funnel, the one-sided Mann-Whitney U tests and
the boxplots. Usage (Linux):  python run_execution.py   [INPUT=../../../data/statistical_validation/inputs]
"""
import os
os.environ.setdefault("BASE", os.path.dirname(os.path.abspath(__file__)))
os.environ.setdefault("INPUT", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "statistical_validation", "inputs"))
# ════════ CONFIG ════════
import os, sys, json, glob, shutil, subprocess, tempfile, time, math
import numpy as np, pandas as pd

BASE = os.environ.get("BASE", "/kaggle/working")
INPUT = os.environ.get("INPUT", "/kaggle/input")
OUT = os.path.join(BASE, "protocolo50_resultados"); os.makedirs(OUT, exist_ok=True)
WORKER = os.path.join(BASE, "worker.py")
N_HEALTHY = 50                                  # execuções da versão saudável (mesmo código)
# mesmo método, mesma entrada e mesmo número de iterações dos exemplos representativos do artigo
EXP = {
    "memory_leak":     {"entry": "remove_Occ",       "args": ["hello", "l"], "iterations": 50_000},
    "thread_leak":     {"entry": "remove_Occ",       "args": ["hello", "l"], "iterations": 50_000},
    "file_leak":       {"entry": "dif_Square",       "args": [5],            "iterations": 5_000},
    "numerical_drift": {"entry": "median_trapezium", "args": [15, 25, 35],   "iterations": 50_000},
}
SAMPLES = 50
LIMITS = {"max_rss_mb": 4_000, "max_threads": 20_000, "max_fds": 15_000, "time_s": 600}
THREAD_STACK_KB = 256
# valor final usado em cada tipo (protocolo): RAM final, threads/RAM, descritores, erro acumulado
METRIC = {"memory_leak": ("rss_final_mb", "Final RSS (MB)"),
          "thread_leak": ("threads_final", "Final active threads"),
          "file_leak": ("fds_final", "Final open FDs"),
          "numerical_drift": ("abs_err_final", "Final accumulated error")}
EXTRA_METRIC = {"thread_leak": ("rss_final_mb", "Final RSS (MB)")}   # o Ermeson pediu RAM final para o thread leak
# erro de execução: a versão com bug NÃO mostrou o sintoma, i.e., ficou abaixo de (máximo do healthy + margem)
MARGIN = {"memory_leak": 10.0, "thread_leak": 100, "file_leak": 100, "numerical_drift": None}
DRIFT_REL_TOL = 1e-6                            # drift: erro relativo final acima da tolerância da validação
BT_ORDER = ["memory_leak", "thread_leak", "file_leak", "numerical_drift"]
LABEL = {"memory_leak": "Memory leak", "thread_leak": "Thread leak", "file_leak": "File descriptor leak",
         "numerical_drift": "Numerical drift"}

# ════════ DADOS: as 50 gerações de cada tipo ════════
# >>> COLOQUE AQUI O CAMINHO DE CADA PASTA (a que tem rag_attempts.json, funil_resumo.json e dataset_*_pares.csv)
# Se deixar "", o notebook procura sozinho em /kaggle/input.
INPUT_DIRS = {
    "memory_leak":     "",   # ex.: /kaggle/input/protocolo50-entradas/bugagingfarm_memory_leak_protocolo50
    "thread_leak":     "",
    "file_leak":       "",
    "numerical_drift": "",
}
GEN = {}
for bt in BT_ORDER:
    d = INPUT_DIRS.get(bt) or ""
    if not d:
        dirs = [x for x in glob.glob(f"{INPUT}/**/bugagingfarm_{bt}_protocolo50", recursive=True)
                if os.path.exists(os.path.join(x, "rag_attempts.json"))]
        d = max(dirs, key=lambda p: len(json.load(open(os.path.join(p, "rag_attempts.json"))))) if dirs else ""
    if not d or not os.path.exists(os.path.join(d, "rag_attempts.json")):
        print(f"[falta] {bt}: pasta não encontrada ({d or 'nenhum caminho'})"); continue
    att = json.load(open(os.path.join(d, "rag_attempts.json")))
    pares = pd.read_csv(glob.glob(os.path.join(d, "dataset_*_pares.csv"))[0])
    funil = json.load(open(os.path.join(d, "funil_resumo.json")))
    GEN[bt] = {"dir": d, "attempts": att, "pares": pares, "funil": funil}
    print(f"{bt:16s} {len(att)} tentativas | {int((pares.label == 1).sum())} válidas no código | "
          f"completo={funil['protocolo_completo']} | {d}")
    if not funil["protocolo_completo"]:
        print(f"   [ATENÇÃO] {bt}: o protocolo ainda não tem as 50 tentativas")
assert len(GEN) == 4, f"faltam tipos de bug: {set(BT_ORDER) - set(GEN)}"

JOBS = []
for bt, g in GEN.items():
    p = g["pares"]; healthy = p[p.label == 0].code.iloc[0]
    base = {"bug_type": bt, "entry": EXP[bt]["entry"], "args": EXP[bt]["args"], "healthy_code": healthy,
            "iterations": EXP[bt]["iterations"]}
    for k in range(1, N_HEALTHY + 1):
        JOBS.append({**base, "key": f"{bt}|healthy|{k}", "version": "healthy", "execucao": k, "source": "healthy",
                     "code": healthy})
    for k, r in enumerate(p[p.label == 1].itertuples(), 1):
        JOBS.append({**base, "key": f"{bt}|aging|{r.source}", "version": "aging", "execucao": k, "source": r.source,
                     "code": r.code, "pattern_id": r.pattern_id})
print(len(JOBS), "execuções")

# ════════ EXECUÇÃO (retomável) ════════
RES_JSONL = os.path.join(OUT, "execucoes.jsonl")
done = {json.loads(l)["key"] for l in open(RES_JSONL)} if os.path.exists(RES_JSONL) else set()

def run_job(job):
    wd = tempfile.mkdtemp(prefix="run_")
    jf, trace = os.path.join(wd, "job.json"), os.path.join(wd, "trace.jsonl")
    json.dump({**job, "workdir": wd, "trace": trace, "samples": SAMPLES, "limits": LIMITS,
               "thread_stack_kb": THREAD_STACK_KB}, open(jf, "w"))
    try:
        p = subprocess.run([sys.executable, WORKER, jf], capture_output=True, text=True, timeout=LIMITS["time_s"] + 180)
        line = [l for l in p.stdout.splitlines() if l.startswith("RESULT ")]
        res = json.loads(line[-1][7:]) if line else {"status": f"crash (exit {p.returncode})", "stderr": p.stderr[-400:]}
    except subprocess.TimeoutExpired:
        res = {"status": "timeout"}
    if "curve" not in res:                           # caiu ou travou: usa o que o trace salvou
        rows = [json.loads(l) for l in open(trace)] if os.path.exists(trace) else []
        res["curve"] = rows
        if rows:
            res["end"] = dict(zip(["rss_mb", "threads", "fds"], rows[-1][1:4]))
            res["iterations_done"] = rows[-1][0]; res["err_last"] = rows[-1][4]; res["abs_err_last"] = rows[-1][5]
    shutil.rmtree(wd, ignore_errors=True)
    rec = {k: job.get(k) for k in ("key", "bug_type", "version", "execucao", "source", "pattern_id")}
    rec.update(res)
    return rec

t_all = time.perf_counter()
with open(RES_JSONL, "a") as fo:
    for n, job in enumerate(JOBS, 1):
        if job["key"] in done: continue
        t = time.perf_counter(); rec = run_job(job)
        fo.write(json.dumps(rec) + "\n"); fo.flush()
        print(f"[{n}/{len(JOBS)}] {job['bug_type']:16s} {job['version']:7s} {str(job['source']):12s} "
              f"{rec['status'][:40]:40s} {time.perf_counter() - t:6.1f}s", flush=True)
print(f"total: {time.perf_counter() - t_all:.0f}s")

# ════════ ANÁLISE ════════
from scipy.stats import mannwhitneyu
R = pd.DataFrame([json.loads(l) for l in open(RES_JSONL)])
R = R[R.bug_type.isin(GEN)]
gv = lambda d, k: d.get(k) if isinstance(d, dict) else np.nan
R["rss_final_mb"] = R.end.apply(lambda d: gv(d, "rss_mb"))
R["threads_final"] = R.end.apply(lambda d: gv(d, "threads"))
R["fds_final"] = R.end.apply(lambda d: gv(d, "fds"))
R["abs_err_final"] = R.get("abs_err_last", pd.Series(0.0, index=R.index)).fillna(0.0)
R["rel_err_final"] = R.get("err_last", pd.Series(0.0, index=R.index)).fillna(0.0)
R["completou"] = R.status.eq("ok")

def symptom(bt, sub_aging, sub_healthy):
    if bt == "numerical_drift":
        return sub_aging.rel_err_final > DRIFT_REL_TOL
    col = METRIC[bt][0]
    return sub_aging[col] > sub_healthy[col].max() + MARGIN[bt]

R["sintoma"] = pd.Series([None] * len(R), index=R.index, dtype="object")
for bt in GEN:
    h = R[(R.bug_type == bt) & (R.version == "healthy")]
    ia = R[(R.bug_type == bt) & (R.version == "aging")].index
    R.loc[ia, "sintoma"] = symptom(bt, R.loc[ia], h).astype(object).values

# 1) CSV no formato pedido: tipo_bug, versao, execucao, valor_final (+ colunas extras)
csv_exec = R.assign(tipo_bug=R.bug_type, versao=R.version,
                    valor_final=[getattr(r, METRIC[r.bug_type][0]) for r in R.itertuples()])
cols = ["tipo_bug", "versao", "execucao", "valor_final", "source", "pattern_id", "status", "iterations_done",
        "rss_final_mb", "threads_final", "fds_final", "abs_err_final", "rel_err_final", "failed_calls", "first_error", "sintoma"]
csv_exec = csv_exec[[c for c in cols if c in csv_exec]].sort_values(["tipo_bug", "versao", "execucao"])
csv_exec.to_csv(os.path.join(OUT, "execucoes_protocolo.csv"), index=False)

# 2) tabela do funil: tipo_bug, total_geracoes, erro_codigo, validas_codigo, erro_execucao, validas_final
fun = []
for bt in BT_ORDER:
    if bt not in GEN: continue
    f = GEN[bt]["funil"]; a = R[(R.bug_type == bt) & (R.version == "aging")]
    fun.append({"tipo_bug": bt, "total_geracoes": f["total_geracoes"], "erro_codigo": f["total_geracoes"] - f["validas_codigo"],
                "validas_codigo": f["validas_codigo"], "erro_execucao": int((a.sintoma == False).sum()),
                "validas_final": int((a.sintoma == True).sum()), "programas_distintos": f["programas_distintos"],
                "erro_geracao_llm": f["erro_geracao_llm"], "aging_pararam_em_trava_ou_cairam": int((~a.completou).sum())})
F = pd.DataFrame(fun); F.to_csv(os.path.join(OUT, "tabela_funil.csv"), index=False)
print("\nFUNIL (código + execução):"); print(F.to_string(index=False))

# 3) estatística: Mann-Whitney unilateral (Healthy < Aging) com as válidas finais e com todas as válidas no código
def stats_row(bt, col, name, grupo):
    h = R[(R.bug_type == bt) & (R.version == "healthy")][col]
    a = R[(R.bug_type == bt) & (R.version == "aging")]
    a = (a[a.sintoma == True] if grupo == "validas_final" else a)[col]
    p = mannwhitneyu(h, a, alternative="less").pvalue if len(a) else np.nan
    return {"tipo_bug": bt, "grupo_aging": grupo, "metrica": name, "n_healthy": len(h), "n_aging": len(a),
            "healthy_mean": h.mean(), "healthy_sd": h.std(), "aging_mean": a.mean(), "aging_sd": a.std(),
            "aging_median": a.median(), "p_value": p}
S = []
for bt in BT_ORDER:
    if bt not in GEN: continue
    for grupo in ["validas_final", "validas_codigo"]:
        S.append(stats_row(bt, *METRIC[bt], grupo))
        if bt in EXTRA_METRIC: S.append(stats_row(bt, *EXTRA_METRIC[bt], grupo))
S = pd.DataFrame(S); S.to_csv(os.path.join(OUT, "tabela_estatistica.csv"), index=False)
pd.set_option("display.width", 250)
print("\nESTATÍSTICA:"); print(S.to_string(index=False, float_format=lambda x: f"{x:.4g}"))
print("\nStatus das execuções com bug:"); print(pd.crosstab(R[R.version == "aging"].bug_type, R[R.version == "aging"].status))
print("\nExecuções com bug SEM sintoma (erro de execução):")
print(R[(R.version == "aging") & (R.sintoma == False)][["bug_type", "source", "pattern_id", "status", "rss_final_mb",
                                                        "threads_final", "fds_final", "rel_err_final"]].to_string(index=False))
# ════════ BOXPLOTS ════════
import matplotlib; matplotlib.use("Agg")
import matplotlib.pyplot as plt
GREEN, RED = "#2e7d32", "#c62828"
def boxplots(grupo, fname):
    fig, axes = plt.subplots(2, 2, figsize=(10, 8))
    for ax, bt in zip(axes.flat, BT_ORDER):
        if bt not in GEN: ax.set_visible(False); continue
        col, name = METRIC[bt]
        h = R[(R.bug_type == bt) & (R.version == "healthy")][col].values
        a = R[(R.bug_type == bt) & (R.version == "aging")]
        a = (a[a.sintoma == True] if grupo == "validas_final" else a)[col].values
        bp = ax.boxplot([h, a], patch_artist=True, widths=0.5)
        ax.set_xticks([1, 2], [f"Healthy (n={len(h)})", f"Aging (n={len(a)})"])
        for patch, c in zip(bp["boxes"], [GREEN, RED]):
            patch.set_facecolor(c); patch.set_alpha(0.35); patch.set_edgecolor(c)
        for med in bp["medians"]: med.set_color("black")
        ax.set_title(LABEL[bt]); ax.set_ylabel(name); ax.grid(axis="y", alpha=0.3)
        if bt == "numerical_drift" and np.nanmax(a, initial=0) > 0:
            ax.set_yscale("symlog", linthresh=1e-9); ax.set_ylim(bottom=0)
    plt.tight_layout(); plt.savefig(os.path.join(OUT, fname), dpi=300); plt.close(fig)
    print("figura:", os.path.join(OUT, fname))
boxplots("validas_final", "boxplots_aging.png")
boxplots("validas_codigo", "boxplots_aging_todas_validas_codigo.png")
shutil.make_archive(os.path.join(BASE, "protocolo50_resultados"), "zip", OUT)
print("zip:", os.path.join(BASE, "protocolo50_resultados.zip"))
