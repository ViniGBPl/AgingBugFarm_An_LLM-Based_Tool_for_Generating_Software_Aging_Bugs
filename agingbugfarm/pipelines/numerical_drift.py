"""AgingBugFarm LLM+RAG generation pipeline for numerical_drift.

Extracted from the Kaggle notebook used in the paper (generation with Qwen3.6-27B + RAG).
Run it through `generate.py` (interactive menu) or `python -m agingbugfarm.cli`; parameters
come from the ABF_PARAMS environment variable (JSON) so this file stays close to the notebook.
"""
import os as _os, json as _json
_P = _json.loads(_os.environ.get("ABF_PARAMS", "{}"))

def display(x):  # notebook helper
    try:
        print(x.to_string(index=False))
    except Exception:
        print(x)



# ═══ configuration ═══
import os, re, json, time, math, ast, csv, random, shutil, textwrap, sys, gc, copy, hashlib, difflib
from collections import Counter
import multiprocessing as mp
import requests, numpy as np, pandas as pd

try:
    mp.set_start_method("fork", force=True)
except RuntimeError:
    pass

BASE_PATH = _P.get("out_dir", _os.path.join(_os.getcwd(), "output"))
OUT_NAME = _P.get("run_name", "numerical_drift")
OUT = os.path.join(BASE_PATH, OUT_NAME)
D = {k: os.path.join(OUT, k) for k in ["codes_orig", "codes_rag", "cand_rag", "raw_rag"]}
for _p in D.values():
    os.makedirs(_p, exist_ok=True)

# ── geral ────────────────────────────────────────────────────────────────
TASK_ID = _P.get("task_id")          # fixed MBPP base method (int) or None = sample methods
N_PER_CONDITION = int(_P.get("n_bugs", 10))   # number of aging bugs to generate
SEED = int(_P.get("seed", 50))
GEN_MODEL = _P.get("gen_model", "qwen3.6:27b")
EMBED_MODEL = _P.get("embed_model", "nomic-embed-text")
OLLAMA_URL = _os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
OLLAMA_EMBED_URL = OLLAMA_URL.replace("/api/generate", "/api/embed")
OLLAMA_OPTIONS = {"num_ctx": int(os.environ.get("NUM_CTX", "16384"))}
if os.environ.get("NUM_PREDICT"):                        # cap on generated tokens (16 GB profile)
    OLLAMA_OPTIONS["num_predict"] = int(os.environ["NUM_PREDICT"])
REQUIRE_SYMPTOM = os.environ.get("REQUIRE_SYMPTOM", "").strip().lower() in ("1", "true", "yes")  # discard candidates the quick probe shows do not age
THINK = os.environ.get("THINK")                          # "false" turns off the reasoning phase of thinking models
BASE_TIMEOUT, TIMEOUT_INCREMENT, MAX_TIMEOUT = 600, 300, 3600
RETRY_SLEEP, MAX_TOTAL_GEN_TIME = 5, 2700
VALIDATION_TIMEOUT = 20
VALIDATION_REL_TOL = 1e-6    # tolerância relativa (e abs 1e-9) do teste 1: o bug pode diferir MUITO pouco do original

# ── tarefas-base (várias funções do MBPP sanitized/test) ─────────────────
TASKS_CONFIG = {
    "n_tasks": 1 if TASK_ID else int(_P.get("n_tasks", N_PER_CONDITION)),   # base methods
    "anchor": None,              # sem âncora: todas as tarefas são sorteadas
    # as 29 funções que já aparecem no dataset unificado (v4): não repetir, para ganhar funções-base novas.
    # Para REUSAR funções de outros tipos, esvazie esta lista (ou deixe só as que não quer).
    "exclude_task_ids": _P.get("exclude_task_ids", []),
    # numerical_drift só faz sentido em função que devolve número
    "require_numeric": True,     # todas as saídas dos test cases são int/float (bool não vale)
    "min_nonzero_frac": 0.5,     # pelo menos metade das saídas é diferente de zero (erro relativo precisa de valor != 0)
    "no_recursion": True,        # função recursiva aplicaria a deriva a cada nível da recursão (e compõe o erro)
    "max_abs_output": 1e15,      # int gigante estoura ao multiplicar por float
    "max_source_chars": 1500,    # evita funções enormes no prompt
    "max_us_per_call": 150,      # a função saudável precisa ser rápida (50 mil chamadas por execução)
    "exclude_words": ["print(", "input(", "random", "sleep", "open("],
}

# ── RAG (editável) ───────────────────────────────────────────────────────
RAG_CONFIG = {
    "prompt_mode": "free",          # "free" = prompt livre (padrão da v2) | "strict" = prompt rígido da v1 (ablação)
    "top_k": None,                  # None = considera todos os padrões do pool; ou um inteiro
    "temperature": 0.5,             # sorteio do padrão: menor = segue o ranking de similaridade; maior = mais uniforme
    "coverage_alpha": 2.0,          # penaliza padrões já usados: peso /= (1 + usos) ** alpha (0 desliga)
    "payload_sizes": [1],           # não se aplica a numerical_drift (o prompt não menciona tamanho)
    "include": None,                # lista de ids permitidos (None = todos)
    "exclude": [],                  # lista de ids proibidos
    "force_patterns": None,         # ex.: ["list_append", "heap_queue"] -> percorre esta lista em ordem, sem sorteio
    "patterns_per_prompt": 2,       # máximo de padrões mostrados no mesmo prompt (1 = só o principal)
    "combine_prob": 0.5,            # chance de acrescentar cada padrão extra (combinações de mecanismos)
    # ── v3: liberdade real para o LLM (anti-cópia do RAG) ──
    "snippet_mode": "none",         # "none" = só título + descrição conceitual (SEM código) | "mini" = 1-2 linhas de dica | "full" = snippet da v2
    "use_directives": True,         # sorteia, por tentativa, cenário de domínio + forma de implementação + tamanho do código acrescentado
    "directive_coverage_alpha": 2.0,# diretivas já usadas pesam menos (força cobertura uniforme); 0 desliga
    "extra_instructions": "",       # texto livre acrescentado ao prompt (no modo free fica como sugestão extra)
    "llm_temperature": 0.9,         # temperatura do gerador (v1 usava o default do Ollama)
    "llm_top_p": 0.95,
    "candidates_factor": 1.0,       # 1.0 = gera só o necessário (sem sobra para seleção)
    "max_attempts_factor": int(_P.get("max_attempts_factor", 4)),   # 1 = exactly N attempts (no replacement of failures)
    "dedupe": bool(_P.get("dedupe", True)),   # drop candidates whose normalized AST repeats
    "select_by_diversity": False,   # False = pega os primeiros válidos de cada tarefa
    "selection_weight_emb": 0.5,    # distância = w * embeddings + (1 - w) * lexical (linhas adicionadas)
    "probe_leak": False,            # True = sonda rápida (erro relativo do começo x fim) em cada candidato; só registra
    "probe_calls": 3000,            # 3 mil chamadas (original e bug lado a lado)
    "prefer_probe_ok": True,        # na seleção, quem a sonda mostrou que NÃO vaza perde prioridade (não é descartado)
    "require_marker": False,        # só vale no modo "strict": exige o identificador do padrão no código
    "user_kb_path": os.path.join(OUT, "rag_kb_user.json"),   # padrões extras (JSON), ver seção 4
}


# ═══ notebook cell 6 ═══
from datasets import load_dataset

_MBPP = load_dataset("google-research-datasets/mbpp", "sanitized", split="test")

def _row_to_task(ex):
    entry = ex["test_list"][0].split("(")[0].replace("assert ", "").strip()
    return {"task_id": f"MBPP/{ex['task_id']}", "original_code": ex["code"],
            "entry_point": entry, "test_cases": list(ex["test_list"])}

def get_mbpp_task(task_id_int):
    for ex in _MBPP:
        if ex["task_id"] == task_id_int:
            return _row_to_task(ex)
    raise ValueError(f"task_id {task_id_int} não encontrado")

print(f"MBPP sanitized/test: {len(_MBPP)} tarefas disponíveis")


# ═══ notebook cell 7 ═══
# ── cliente Ollama (só o gerador; sem hot-swap, sem juiz) ─────────────────
def _extract_code(full_text):
    """Pega o bloco de código final. Se houver vários, usa o maior que contém uma função."""
    t = full_text.split("</think>")[-1].strip()
    blocks = re.findall(r"```(?:python|py)?[ \t]*\n(.*?)```", t, flags=re.S)
    if blocks:
        with_def = [b for b in blocks if "def " in b]
        return max(with_def or blocks, key=len).strip()
    if "```" in t:                                   # bloco aberto e nunca fechado
        return t.split("```", 1)[1].split("\n", 1)[-1].strip()
    return t

def llm_generate(prompt, tag="", options=None):
    """Gera código; só desiste após MAX_TOTAL_GEN_TIME. `options` sobrescreve OLLAMA_OPTIONS (ex.: temperature)."""
    payload = {"model": GEN_MODEL, "prompt": prompt, "stream": False, "options": {**OLLAMA_OPTIONS, **(options or {})}}
    if THINK is not None:
        payload["think"] = THINK.strip().lower() in ("1", "true", "yes")
    attempt, timeout, t0 = 0, BASE_TIMEOUT, time.monotonic()
    while True:
        attempt += 1
        if time.monotonic() - t0 > MAX_TOTAL_GEN_TIME:
            raise TimeoutError(f"desistiu de gerar ({tag}) após {attempt - 1} tentativas")
        try:
            print(f"    [gen {tag}] tentativa {attempt} (timeout={timeout}s)...", flush=True)
            r = requests.post(OLLAMA_URL, json=payload, timeout=timeout)
            r.raise_for_status()
            out = _extract_code(r.json()["response"])
            if not out.strip():
                raise ValueError("resposta vazia após extração do bloco")
            return out
        except requests.exceptions.Timeout:
            timeout = min(timeout + TIMEOUT_INCREMENT, MAX_TIMEOUT)
        except requests.exceptions.ConnectionError as e:
            print(f"    erro de conexão ({e}); aguardando {RETRY_SLEEP}s"); time.sleep(RETRY_SLEEP)
        except (KeyError, ValueError) as e:
            print(f"    resposta inválida ({e}); tentando de novo"); time.sleep(RETRY_SLEEP)

# ── validação estrutural (teste 1): saída aging == saída healthy nos test_cases ──
def parse_args(test_cases, entry_point):
    out = []
    for tc in test_cases:
        try:
            call = tc.split("assert ")[1].split("==")[0].strip()
            a = eval(call[len(entry_point) + 1: -1])
            out.append(a if isinstance(a, tuple) else (a,))
        except Exception:
            out.append(())
    return out

def load_function(code_str, entry_point):
    ns = {}
    try:
        exec(compile(code_str, "<string>", "exec"), ns)
    except Exception as e:
        return None, f"compile/exec error: {e}"
    fn = ns.get(entry_point)
    return (fn, None) if fn else (None, f"entry_point '{entry_point}' não encontrado")

def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)

def same_output(hv, bv, rel=None):
    """Números: iguais dentro da tolerância relativa. Qualquer outra coisa: igualdade exata."""
    rel = VALIDATION_REL_TOL if rel is None else rel
    if _is_num(hv) and _is_num(bv):
        return math.isclose(hv, bv, rel_tol=rel, abs_tol=1e-9)
    return hv == bv

def validate_code_level(healthy_code, buggy_code, entry_point, test_cases):
    hf, err = load_function(healthy_code, entry_point)
    if err: return False, f"healthy falhou ao carregar: {err}"
    bf, err = load_function(buggy_code, entry_point)
    if err: return False, f"code_error: {err}"
    args_list = parse_args(test_cases, entry_point)
    if not args_list: return False, "code_error: sem argumentos nos test_cases"
    for i, args in enumerate(args_list):
        try: hv = hf(*args)
        except Exception: continue
        try: bv = bf(*args)
        except Exception as e: return False, f"code_error: exceção no test_case {i}: {e}"
        if not same_output(hv, bv):
            return False, f"code_error: saída divergente no test_case {i} (healthy={hv!r}, aging={bv!r})"
    return True, "ok"

def _val_worker(h, b, ep, tcs, q):
    _dn = os.open(os.devnull, os.O_WRONLY); os.dup2(_dn, 1); os.dup2(_dn, 2)   # the tested program's prints/logs do not reach the terminal
    sys.stdout = open(os.devnull, "w"); sys.stderr = sys.stdout
    try: q.put(validate_code_level(h, b, ep, tcs))
    except Exception as e: q.put((False, f"code_error: exceção inesperada: {e}"))
    q.close(); q.join_thread()
    os._exit(0)      # sai sem esperar nada; os descritores abertos são fechados pelo SO

def validate_isolated(healthy_code, buggy_code, entry_point, test_cases, timeout=None):
    """Valida em subprocesso (fork) com timeout, para um código ruim nunca derrubar o kernel."""
    timeout = timeout or VALIDATION_TIMEOUT
    q = mp.Queue(); p = mp.Process(target=_val_worker, args=(healthy_code, buggy_code, entry_point, test_cases, q))
    p.start(); p.join(timeout)
    if p.is_alive():
        p.terminate(); p.join(5)
        if p.is_alive(): p.kill(); p.join()
        return False, f"code_error: validação travou (>{timeout}s)"
    try: return q.get_nowait()
    except Exception: return False, f"code_error: subprocesso sem resultado (exitcode={p.exitcode})"

# ── sonda rápida de vazamento (só registra; não é critério de aceite) ────────
import psutil

def _probe_worker(code_str, healthy_code, entry, args_list, n, q):
    _dn = os.open(os.devnull, os.O_WRONLY); os.dup2(_dn, 1); os.dup2(_dn, 2)   # the tested program's prints/logs do not reach the terminal
    sys.stdout = open(os.devnull, "w"); sys.stderr = sys.stdout
    ns, hs = {}, {}
    try:
        exec(compile(code_str, "<probe>", "exec"), ns); fn = ns[entry]
        exec(compile(healthy_code, "<healthy>", "exec"), hs); hf = hs[entry]
    except Exception as e:
        q.put({"ok": False, "error": str(e)}); q.close(); q.join_thread(); os._exit(0)
    errs, bad = [], 0
    for i in range(n):
        a = args_list[i % len(args_list)]
        try: hv = hf(*copy.deepcopy(a)); bv = fn(*copy.deepcopy(a))
        except Exception: bad += 1; continue
        if _is_num(hv) and _is_num(bv):
            if not (math.isfinite(bv)): bad += 1; continue
            errs.append(abs(bv - hv) / abs(hv) if abs(hv) > 1e-9 else abs(bv - hv))
    k = 50
    if len(errs) < 2 * k:
        q.put({"ok": False, "error": "poucas chamadas comparáveis"})
    else:
        q.put({"ok": True, "err_first": float(np.mean(errs[:k])), "err_last": float(np.mean(errs[-k:])), "bad": bad})
    q.close(); q.join_thread()
    os._exit(0)

def probe_leak(code_str, t, n=None, timeout=120):
    """Roda `n` chamadas do original e do bug lado a lado e compara o erro relativo do começo com o do fim.
    probe_ok=True quando o erro do fim é pelo menos 5x o do começo e passa de 1e-7. None quando a sonda não conclui."""
    n = n or RAG_CONFIG["probe_calls"]
    none = {"probe_ok": None, "probe_err_first": None, "probe_err_last": None}
    args_list = parse_args(t["test_cases"], t["entry_point"])
    q = mp.Queue(); p = mp.Process(target=_probe_worker, args=(code_str, t["original_code"], t["entry_point"], args_list, n, q))
    p.start(); p.join(timeout)
    if p.is_alive():
        p.terminate(); p.join(5)
        if p.is_alive(): p.kill(); p.join()
        return none
    try: r = q.get(timeout=2)
    except Exception: return none
    if not r.get("ok"): return none
    ef, el = r["err_first"], r["err_last"]
    return {"probe_ok": bool(el >= max(5 * ef, 1e-7)), "probe_err_first": ef, "probe_err_last": el}


# ═══ notebook cell 8 ═══
# ── escolha das tarefas-base ──────────────────────────────────────────────
# Critérios: uma única função top-level, sem print/input/random/sleep/open, todos os test cases parseáveis,
# e a função saudável roda sem exceção e rápido (cada código é executado 50 mil vezes).
def _task_probe_worker(code, entry, args_list, q):
    ns = {}
    try:
        exec(compile(code, "<task>", "exec"), ns); fn = ns[entry]
        outs = [fn(*copy.deepcopy(a)) for a in args_list]
        isnum = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
        numeric = all(isnum(o) for o in outs)
        nonzero = sum(1 for o in outs if isnum(o) and abs(o) > 1e-9) / max(1, len(outs))
        t0 = time.perf_counter(); n = 0
        for _ in range(40):
            for a in args_list:
                fn(*copy.deepcopy(a)); n += 1
        q.put({"ok": True, "us": (time.perf_counter() - t0) / n * 1e6, "numeric": numeric, "nonzero": nonzero, "max_abs": max([abs(o) for o in outs if isnum(o)] or [0])})
    except Exception as e:
        q.put({"ok": False, "error": f"{type(e).__name__}: {e}"})

def task_eligible(t, cfg):
    code = t["original_code"]
    if len(code) > cfg["max_source_chars"]: return False, "fonte grande"
    if any(w in code for w in cfg["exclude_words"]): return False, "palavra excluída"
    if not re.fullmatch(r"[A-Za-z_]\w*", t["entry_point"]): return False, "entry_point inválido"
    try: tree = ast.parse(code)
    except SyntaxError: return False, "sintaxe"
    fns = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(fns) != 1 or fns[0].name != t["entry_point"] or any(isinstance(n, ast.ClassDef) for n in tree.body):
        return False, "estrutura (não é uma função única)"
    if cfg.get("no_recursion") and any(isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == t["entry_point"]
                                       for n in ast.walk(fns[0])): return False, "recursiva"
    if not all("==" in tc for tc in t["test_cases"]): return False, "test case sem =="
    args_list = parse_args(t["test_cases"], t["entry_point"])
    if not args_list or any(len(a) == 0 for a in args_list): return False, "argumentos não parseáveis"
    q = mp.Queue(); p = mp.Process(target=_task_probe_worker, args=(code, t["entry_point"], args_list, q))
    p.start(); p.join(30)
    if p.is_alive():
        p.terminate(); p.join(5)
        if p.is_alive(): p.kill(); p.join()
        return False, "travou"
    try: r = q.get(timeout=2)
    except Exception: return False, "sem resultado"
    if not r["ok"]: return False, f"saudável falha ({r['error'][:40]})"
    if cfg.get("require_numeric") and not r["numeric"]: return False, "retorno não numérico"
    if r["nonzero"] < cfg.get("min_nonzero_frac", 0): return False, "retorno quase sempre zero"
    if r["max_abs"] > cfg.get("max_abs_output", 1e15): return False, "saída muito grande (int enorme estoura em float)"
    if r["us"] > cfg["max_us_per_call"]: return False, f"lenta ({r['us']:.0f} µs/chamada)"
    return True, f"{r['us']:.1f} µs/chamada"

def pick_tasks(cfg=TASKS_CONFIG, seed=SEED):
    rng = random.Random(seed)
    rows = [_row_to_task(ex) for ex in _MBPP]
    anchor = [t for t in rows if t["task_id"] == f"MBPP/{cfg['anchor']}"]
    excl = set(cfg.get("exclude_task_ids") or [])
    rest = [t for t in rows if t["task_id"] != f"MBPP/{cfg['anchor']}" and t["task_id"] not in excl]
    rng.shuffle(rest)
    chosen, why = [], Counter()
    for t in anchor + rest:
        if len(chosen) >= cfg["n_tasks"]: break
        ok, info = task_eligible(t, cfg)
        if ok: chosen.append({**t, "us_per_call": info})
        else:
            why[info.split(" (")[0]] += 1
            if t in anchor: print(f"[aviso] tarefa âncora {t['task_id']} inelegível: {info}")
    if len(chosen) < cfg["n_tasks"]:
        print(f"[aviso] só {len(chosen)}/{cfg['n_tasks']} tarefas elegíveis")
    return chosen, why

def find_mbpp_task(task_id_int):
    for cfg_name in ["sanitized", "full"]:
        for split in ["test", "train", "validation", "prompt"]:
            try:
                ds = load_dataset("google-research-datasets/mbpp", cfg_name, split=split)
            except Exception:
                continue
            for ex in ds:
                if ex["task_id"] == int(task_id_int):
                    return _row_to_task(ex)
    raise ValueError(f"MBPP/{task_id_int} not found")

if TASK_ID:   # fixed base method (as in the statistical validation of the paper)
    _t = find_mbpp_task(TASK_ID)
    _ok, _info = task_eligible(_t, TASKS_CONFIG)
    if not _ok:
        print(f"[warning] MBPP/{TASK_ID} does not pass the eligibility filters ({_info}); using it anyway.")
    TASKS, _why_rejected = [{**_t, "us_per_call": _info}], Counter()
else:
    TASKS, _why_rejected = pick_tasks()

TASK_BY_KEY = {t["task_id"]: t for t in TASKS}
task = TASKS[0]                       # tarefa âncora (compatibilidade com as células de sanidade da KB)
PER_TASK = math.ceil(N_PER_CONDITION / len(TASKS))
print(f"{len(TASKS)} tarefas selecionadas ({PER_TASK} códigos por tarefa); rejeitadas por motivo: {dict(_why_rejected)}")
display(pd.DataFrame([{"task_id": t["task_id"], "entry_point": t["entry_point"],
                       "linhas": len(t["original_code"].splitlines()), "saudável": t["us_per_call"]} for t in TASKS])) \
    if "display" in globals() else print([t["task_id"] for t in TASKS])
print("\nPrimeira tarefa:", task["task_id"], task["entry_point"]); print(task["original_code"])


# ═══ notebook cell 10 ═══
BASE_KB = [
    {"id": "float_accumulator", "title": "Biased float accumulator scaling the result",
     "description": "A module-level float is updated on every call with a tiny biased increment (it never resets or converges) and then added to or multiplied into the returned number. The first calls are practically exact, but the relative error grows linearly with the number of calls.",
     "fits": "Any function that returns a number. The simplest and most common numerical drift.",
     "header": "_leak_acc = 0.0",
     "injected": "global _leak_acc\n_leak_acc += 1e-8",
     "ret": "{RET} * (1.0 + _leak_acc)",
     "marker": "_leak_acc"},
    {"id": "compounding_scale", "title": "Scale factor that compounds on every call",
     "description": "A module-level scale (or a decorator / context manager holding one) is multiplied by a factor slightly above 1 on every call and then applied to the returned value. The error compounds geometrically instead of adding up, so it accelerates over time.",
     "fits": "Any function that returns a number; mimics gain or unit-conversion state that is never reset.",
     "header": "_leak_scale = 1.0",
     "injected": "global _leak_scale\n_leak_scale *= 1.0000000125",
     "ret": "{RET} * _leak_scale",
     "marker": "_leak_scale"},
    {"id": "float32_ticker", "title": "Low-precision (float32) accumulator",
     "description": "An accumulator is stored with low precision (float32 through struct or numpy, or a value rounded to a few digits) and nudged on every call. Each update rounds to the nearest representable value, so the rounding error does not cancel out: it builds up with the number of calls and biases the result.",
     "fits": "Any function that returns a number; mimics single-precision sensors, tickers and clocks.",
     "header": "import struct\n_leak_f32 = 0.0",
     "injected": "global _leak_f32\n_leak_f32 = struct.unpack('f', struct.pack('f', _leak_f32 + 3e-8))[0]",
     "ret": "{RET} * (1.0 + _leak_f32)",
     "marker": "_leak_f32"},
    {"id": "class_calibrator", "title": "Calibrator object whose factor creeps on every step",
     "description": "A small helper class (a calibrator, scaler or statistics collector) keeps a correction factor as instance or class state. Every call advances it a little and the returned value is multiplied by the current factor. The object is created once at module level (or shared as a class attribute), so the state is never reset.",
     "fits": "Any function that returns a number; mimics calibration state kept in an object.",
     "header": "class _LeakCalibrator:\n    def __init__(self):\n        self.k = 1.0\n    def step(self):\n        self.k += 2e-8\n        return self.k\n\n_leak_cal = _LeakCalibrator()",
     "injected": "_leak_cal.step()",
     "ret": "{RET} * _leak_cal.k",
     "marker": "_LeakCalibrator"},
    {"id": "lru_cached_gain", "title": "Gain factors cached by a call counter",
     "description": "A gain or correction factor is obtained from an unbounded cache (functools.lru_cache or a dict) keyed by a call counter, so every call computes and stores a new factor that is slightly larger than the previous one and applies it to the result. The error grows with the number of calls and the cache keeps growing too.",
     "fits": "Any function that returns a number; mimics calibration tables that are never pruned.",
     "header": "import itertools\nfrom functools import lru_cache\n_leak_ticks = itertools.count(1)\n\n@lru_cache(maxsize=None)\ndef _leak_gain(tick):\n    return 1.0 + tick * 1e-8",
     "injected": "_leak_g = _leak_gain(next(_leak_ticks))",
     "ret": "{RET} * _leak_g",
     "marker": "_leak_gain"},
]

REQUIRED_KEYS = ["id", "title", "description", "fits", "header", "injected", "marker"]

def _load_user_kb(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return []

USER_KB = _load_user_kb(RAG_CONFIG["user_kb_path"])

def rebuild_kb():
    """Recalcula LEAK_KB = BASE_KB + padrões do usuário (mesmo id = o do usuário vence)."""
    global LEAK_KB, KB_BY_ID
    merged = {e["id"]: e for e in BASE_KB}
    for e in USER_KB:
        merged[e["id"]] = e
    LEAK_KB, KB_BY_ID = list(merged.values()), merged

rebuild_kb()

def fill(text, size):
    """Substitui {SIZE} e {SIZE_SMALL}. (str.replace: o código tem chaves próprias.)"""
    return text.replace("{SIZE_SMALL}", str(max(1, size // 10))).replace("{SIZE}", str(size))

def ast_inject(original_code, entry, size):
    """Injeção determinística (sem LLM): header antes da função, injected nas primeiras linhas do corpo e,
    quando o padrão tem `ret`, cada `return X` da função vira `return ret.format(RET=X)`."""
    tree = ast.parse(original_code)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef))
    names = [a.arg for a in fn.args.posonlyargs + fn.args.args] \
            + ([fn.args.vararg.arg] if fn.args.vararg else []) + [a.arg for a in fn.args.kwonlyargs]
    if entry.get("ret"):
        class _R(ast.NodeTransformer):
            def visit_FunctionDef(self, node): return node            # não entra em funções aninhadas
            visit_AsyncFunctionDef = visit_FunctionDef
            def visit_Lambda(self, node): return node
            def visit_Return(self, node):
                if node.value is None: return node
                expr = entry["ret"].replace("{RET}", "(" + ast.unparse(node.value) + ")")
                node.value = ast.parse(expr, mode="eval").body
                return node
        fn.body = [_R().visit(s) for s in fn.body]
    inj = fill(entry["injected"], size).replace("<ARGS>", ", ".join(names) or "None")
    fn.body[0:0] = ast.parse(inj).body
    tree.body[0:0] = ast.parse(fill(entry["header"], size)).body
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)

print(f"KB: {len(LEAK_KB)} padrões ({len(USER_KB)} do usuário)")

# ═══ notebook cell 11 ═══
def add_pattern(id, title, description, fits, header, injected, marker, ret=None, adapt=None, save=True):
    """Adiciona/substitui um padrão na KB. Use <ARGS> nos textos de código; `ret` usa {RET} para o valor devolvido."""
    e = {"id": id, "title": title, "description": description, "fits": fits,
         "header": header, "injected": injected, "marker": marker}
    if ret: e["ret"] = ret
    if adapt: e["adapt"] = adapt
    global USER_KB
    USER_KB = [x for x in USER_KB if x["id"] != id] + [e]
    rebuild_kb()
    if save:
        with open(RAG_CONFIG["user_kb_path"], "w", encoding="utf-8") as f:
            json.dump(USER_KB, f, ensure_ascii=False, indent=2)
    print(f"padrão '{id}' registrado. KB agora tem {len(LEAK_KB)} padrões.")

# tarefa sintética só para a sanidade da KB (não depende das funções sorteadas do MBPP)
KB_DEMO = {"original_code": "def kb_demo(a, b):\n    s = 0\n    for x in a:\n        s += x * b\n    return s + 1\n",
           "entry_point": "kb_demo", "test_cases": ["assert kb_demo([1, 2, 3], 2) == 13", "assert kb_demo([4], 3) == 13"]}

def check_kb(size=1000):
    """Sanidade da KB: injeta cada padrão via AST numa função sintética e roda o teste 1 + marcador."""
    rows = []
    for e in LEAK_KB:
        miss = [k for k in REQUIRED_KEYS if not e.get(k)]
        if miss:
            rows.append({"id": e.get("id"), "ok": False, "detalhe": f"campos ausentes: {miss}"}); continue
        try:
            c = ast_inject(KB_DEMO["original_code"], e, size)
            ok, why = validate_isolated(KB_DEMO["original_code"], c, KB_DEMO["entry_point"], KB_DEMO["test_cases"])
            if ok and e["marker"] not in c: ok, why = False, "marcador não aparece no código injetado"
        except Exception as ex:
            ok, why = False, f"{type(ex).__name__}: {ex}"
        rows.append({"id": e["id"], "ok": ok, "detalhe": why})
    return pd.DataFrame(rows)

# Exemplo de padrão novo (descomente para testar):
# add_pattern("my_drift_pattern", "Meu padrão", "Descrição para o LLM...", "Quando se aplica...",
#             header="_my_bias = 0.0", injected="global _my_bias\n_my_bias += 1e-8",
#             ret="{RET} + _my_bias * abs({RET})", marker="_my_bias")

_kb_check = check_kb()
display(_kb_check) if "display" in globals() else print(_kb_check)
assert _kb_check.ok.all(), "há padrões inválidos na KB, veja a tabela acima"

# ═══ notebook cell 13 ═══
_INDEX = {"sig": None, "vecs": None, "row": None}

def embed_texts(texts, prefix):
    r = requests.post(OLLAMA_EMBED_URL, json={"model": EMBED_MODEL, "input": [prefix + t for t in texts],
                                              "keep_alive": 0}, timeout=300)
    r.raise_for_status()
    v = np.array(r.json()["embeddings"], dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)

def _doc_text(e):
    return f"{e['title']}. {e['description']} Applies when: {e['fits']}\n{e['header']}\n{e['injected']}"

def _ensure_index():
    """(Re)indexa a KB sempre que ela mudar (ex.: depois de add_pattern)."""
    sig = tuple((e["id"], _doc_text(e)) for e in LEAK_KB)
    if _INDEX["sig"] != sig:
        _INDEX["vecs"] = np.vstack([embed_texts([_doc_text(e) for e in LEAK_KB[i:i + 16]], "search_document: ")
                                    for i in range(0, len(LEAK_KB), 16)])
        _INDEX["row"] = {e["id"]: i for i, e in enumerate(LEAK_KB)}
        _INDEX["sig"] = sig
        print(f"[rag] KB indexada: {len(LEAK_KB)} documentos")
    return _INDEX

_QCACHE = {}
def _pool(cfg):
    ids = [e["id"] for e in LEAK_KB]
    if cfg.get("include"): ids = [i for i in ids if i in cfg["include"]]
    ids = [i for i in ids if i not in (cfg.get("exclude") or [])]
    if not ids: raise ValueError("pool de padrões vazio (revise include/exclude)")
    return [KB_BY_ID[i] for i in ids]

def retrieve_patterns(original_code, cfg):
    idx = _ensure_index()
    if original_code not in _QCACHE:
        _QCACHE[original_code] = embed_texts([original_code], "search_query: ")[0]
    pool = _pool(cfg)
    sims = np.array([idx["vecs"][idx["row"][e["id"]]] @ _QCACHE[original_code] for e in pool])
    order = np.argsort(-sims)[: cfg.get("top_k") or len(pool)]
    return [(pool[i], float(sims[i])) for i in order]

def pick_pattern(cands, usage, rng, cfg):
    w = [math.exp(s / cfg["temperature"]) / (1 + usage.get(e["id"], 0)) ** cfg["coverage_alpha"] for e, s in cands]
    return rng.choices(cands, weights=w, k=1)[0]

def fn_param_names(original_code):
    fn = next(n for n in ast.parse(original_code).body if isinstance(n, ast.FunctionDef))
    a = fn.args
    return [x.arg for x in a.posonlyargs + a.args] + ([a.vararg.arg] if a.vararg else []) + [x.arg for x in a.kwonlyargs]

# ── prompt LIVRE (v3): o padrão é só uma IDEIA; o código é escrito do zero ───────────────────────
FREE_PROMPT = """You are an expert Python developer helping to build a benchmark of SOFTWARE AGING bugs.

Rewrite the function below so that it contains a realistic NUMERICAL DRIFT bug: the returned values slowly drift away from the correct ones as the function is called thousands of times (accumulated rounding or bias error, a correction factor that keeps creeping, state that compounds), while the very first calls still return practically the same numbers as the original.

Below you get {n_patterns} reference mechanism{plural} retrieved from a knowledge base of real-world numerical drift bugs. {it_them_cap} only describe{s_verb} the IDEA of the bug. {code_note}Adapt, combine or reinterpret the idea so that it fits naturally into THIS function. You decide where the state lives, how it is updated, which names, helper functions or classes to use, and how it is disguised as ordinary code (a calibration factor, a smoothing filter, a unit conversion, a running statistic...). Surprise us: avoid the most obvious version of the mechanism.

{patterns}
{directives}{extra}
Rules for the drift: the state is updated on EVERY call and is never reset. The drift must start SLOWLY. The hidden tests call the function several times in the same process and compare every result with the original using a relative tolerance of 1e-6, so after the first 100 calls the relative difference must still be below 1e-7. A safe budget is a relative change of about 1e-9 per call, or no change at all during a warm-up of the first 1000 calls followed by a slow creep, so the error only becomes visible after thousands of calls and reaches roughly 1e-5 to 1e-2 after 50000 calls. Before answering, check your constants: estimate the relative error after 3, 100 and 50000 calls. The function must always return a plain number (int or float) of the same kind as the original, never NaN or infinity, never an exception, no randomness and no printing. If you change a module-level variable inside a function, declare it with `global` (or `nonlocal` for closures), otherwise Python raises UnboundLocalError.

The only hard requirement: keep the original function name and its parameters, and keep the first results practically identical to the original (hidden tests compare the outputs with a tight relative tolerance). Output the complete Python code in a single ```python block.

### ORIGINAL CODE:
{code}
"""

def _snippet(entry, size, params, mode="full"):
    args = ", ".join(params) or "None"
    if mode == "mini":    # só 1-2 linhas de dica, sem o bloco completo
        line = fill(entry["injected"], size).replace("<ARGS>", args).strip().splitlines()[-1]
        return line
    return (f"# module level\n{fill(entry['header'], size)}\n\n# inside the function\n"
            f"{fill(entry['injected'], size).replace('<ARGS>', args)}")

# ── diretivas sorteadas por tentativa: cenário, forma de implementação e quantidade de código ──
SCENARIOS = ["physics simulation step", "feature scaler for a machine-learning pipeline", "financial interest accrual",
             "sensor calibration service", "clock synchronizer", "billing and tax engine", "unit conversion service",
             "running statistics collector", "currency exchange converter", "scientific data logger",
             "signal smoothing filter", "game physics engine"]
SHAPES = ["a few inline statements inside the function", "a helper function called by the main function",
          "a small helper class with a couple of methods", "a decorator wrapped around the function",
          "a context manager used inside the function", "a closure / factory that keeps the state",
          "a module-level registry object with register/lookup helpers"]
SIZES_CODE = ["minimal: roughly 3-8 added lines", "moderate: roughly 10-25 added lines, including at least one branch (if/else)",
              "elaborate: roughly 25-50 added lines, including at least one branch and one loop or comprehension"]
ROUTES = ["a class attribute shared by all instances, updated by helper objects created on every call, that produces a correction factor",
          "a module-level float (or a few floats) that is updated on every call and then added to or multiplied into the result",
          "a low-precision accumulator (float32 through struct or numpy, or a value kept with few digits) whose rounding error grows with the number of calls",
          "an exponential moving average or running mean that is updated with a slightly biased formula and never converges to the exact value",
          "a cache keyed by a call counter that returns gain or correction factors, so the factor changes on every call",
          "a decorator or context manager that rescales the returned number with a state that keeps compounding",
          "a calibration or gain table (dict, list or deque) that is refined a little on every call and read back to scale the result",
          "a closure or default argument that captures a mutable numeric state which creeps a little on every call"]
DIRECTIVE_POOLS = {"scenario": SCENARIOS, "shape": SHAPES, "code_size": SIZES_CODE, "route": ROUTES}

def draw_directives(rng, used, cfg):
    """Sorteia uma opção de cada eixo, com peso 1/(1+usos)^alpha (cobre o espaço de forma uniforme)."""
    a, out = cfg.get("directive_coverage_alpha", 2.0), {}
    for axis, pool in DIRECTIVE_POOLS.items():
        w = [1.0 / (1 + used[axis][o]) ** a for o in pool]
        out[axis] = rng.choices(pool, weights=w, k=1)[0]
    return out

def _directive_text(d):
    if not d: return ""
    return ("Design directives for this variant (follow them; they are what makes this variant different from the others):\n"
            f"- Theme: dress the code up as part of this kind of system: {d['scenario']} (names, comments, helper data structures), "
            "but the function signature and behaviour must stay the same.\n"
            f"- Shape: implement the drift using {d['shape']}.\n"
            f"- Route: the drift comes from {d['route']}.\n"
            f"- Amount of new code: {d['code_size']}.\n")

def build_free_prompt(entries, t, size, cfg, directives=None):
    params = fn_param_names(t["original_code"])
    mode = cfg.get("snippet_mode", "none")
    blocks = []
    for k, e in enumerate(entries, 1):
        blk = f"### Reference mechanism {k}: {e['id']} - {e['title']}\n{e['description']}\n"
        if mode in ("mini", "full"):
            lab = "Hint (one line, do not copy)" if mode == "mini" else "Minimal illustration (do not copy literally)"
            blk += f"{lab}:\n```python\n{_snippet(e, size, params, mode)}\n```\n"
        blocks.append(blk)
    extra = (cfg.get("extra_instructions") or "").strip()
    one = len(entries) == 1
    return FREE_PROMPT.format(n_patterns=len(entries), plural="" if one else "s", it_them_cap="It" if one else "They",
                              s_verb="s" if one else "",
                              code_note="No reference code is provided on purpose: write the implementation yourself, from scratch. " if mode == "none" else "",
                              patterns="\n".join(blocks), directives=_directive_text(directives), size=size,
                              extra=(extra + "\n") if extra else "", code=t["original_code"])

# ── prompt RÍGIDO da v1 (só para ablação: prompt_mode="strict") ───────────
RAG_PROMPT = """You are an expert Python developer. Your task is to inject a MEMORY LEAK bug into the provided code.
The leak mechanism to use was RETRIEVED from a knowledge base of real-world Python memory-leak patterns.
You MUST apply exactly this mechanism.

### RETRIEVED PATTERN: {pattern_id} - {title}
{description}

### EXAMPLE INPUT:
def process_data(a, b):
    val = a + b
    return val

### EXAMPLE OUTPUT:
```python
{example_output}
```

### CRITICAL RULES TO AVOID CRASHES:
{rules}

### ORIGINAL CODE:
{code}
"""

def render_example(entry, size):
    inj = fill(entry["injected"], size).replace("<ARGS>", "a, b")
    return fill(entry["header"], size) + "\n\ndef process_data(a, b):\n" + textwrap.indent(inj, "    ") + "\n    val = a + b\n    return val"

def build_strict_prompt(entry, original_code, size, cfg):
    rules = [
        "PREVENT NameError: your output MUST start with the module-level block shown in the example output "
        "(everything BEFORE `def process_data`), copied exactly. Never put that block inside the function.",
        "PREVENT Signature Error: DO NOT RENAME the function. Copy the exact `def <name>(<args>):` line from the original code.",
        "INJECTION POINT: put the injected lines of the example (everything between the `def` line and `val = a + b`) "
        "as the FIRST statements inside the function body, with the same indentation.",
        "PREVENT Logic Errors: paste the ENTIRE original function body verbatim below the injected lines. "
        "Do not alter the logic or `return` statements.",
        f"KEEP THE NUMBERS: use the payload size {size} exactly as in the example.",
    ]
    if entry.get("adapt"): rules.append("ADAPTATION: " + entry["adapt"])
    if cfg.get("extra_instructions"): rules.append(cfg["extra_instructions"].strip())
    rules.append("NO CHITCHAT: output ONLY the Python code block starting with ```python. No explanations.")
    return RAG_PROMPT.format(pattern_id=entry["id"], title=entry["title"], description=entry["description"],
                             example_output=render_example(entry, size),
                             rules="\n".join(f"{i}. {r}" for i, r in enumerate(rules, 1)), code=original_code)

def _load_json(path):
    return json.load(open(path, encoding="utf-8")) if os.path.exists(path) else []

def _save_json(path, obj):
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def _norm_code(code):
    try: return ast.unparse(ast.parse(code))
    except SyntaxError: return code

def _norm_hash(task_id, code):
    return hashlib.md5((task_id + "\n" + _norm_code(code)).encode()).hexdigest()

# ── correção automática de `global` (UnboundLocalError é o erro mais comum nesse tipo) ──────────────
_UNBOUND_RE = re.compile(r"local variable '(\w+)'")

def add_global(code, names):
    """Declara `global nome` no início de cada função de topo que atribui a `nome` (e ainda não declara)."""
    try: tree = ast.parse(code)
    except SyntaxError: return code, False
    changed = False
    mod_names = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                 for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
    for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef)]:
        declared = {x for n in ast.walk(fn) if isinstance(n, (ast.Global, ast.Nonlocal)) for x in n.names}
        assigned = {t.id for n in ast.walk(fn) for t in ([n.target] if isinstance(n, (ast.AugAssign, ast.AnnAssign)) else
                    (n.targets if isinstance(n, ast.Assign) else [])) if isinstance(t, ast.Name)}
        need = sorted((set(names) & assigned & mod_names) - declared)
        if need:
            pos = 1 if (fn.body and isinstance(fn.body[0], ast.Expr) and isinstance(getattr(fn.body[0], "value", None), ast.Constant)
                        and isinstance(fn.body[0].value.value, str)) else 0
            fn.body.insert(pos, ast.Global(names=need)); changed = True
    if not changed: return code, False
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), True

def validate_with_fix(t, code):
    """Teste 1; se falhar por variável local sem valor (global esquecido), acrescenta `global` e valida de novo (1 vez)."""
    ok, why = validate_isolated(t["original_code"], code, t["entry_point"], t["test_cases"])
    if ok: return ok, why, code
    m = _UNBOUND_RE.search(why)
    if m:
        fixed, changed = add_global(code, [m.group(1)])
        if changed:
            ok2, why2 = validate_isolated(t["original_code"], fixed, t["entry_point"], t["test_cases"])
            if ok2: return True, "ok (global acrescentado)", fixed
    return ok, why, code

F_ATTEMPTS = os.path.join(OUT, "rag_attempts.json")
F_CANDS = os.path.join(OUT, "rag_candidates.json")

def generate_rag_candidates(tasks, per_task, **overrides):
    """Gera candidatos VÁLIDOS (teste 1) por tarefa: `per_task * candidates_factor` cada. Retoma de onde parou.
    Qualquer chave de RAG_CONFIG pode ser sobrescrita por argumento."""
    cfg = {**RAG_CONFIG, **overrides}
    n_cand_task = max(per_task, math.ceil(per_task * cfg["candidates_factor"]))
    max_att_task = n_cand_task * cfg["max_attempts_factor"]
    attempts, cands = _load_json(F_ATTEMPTS), _load_json(F_CANDS)
    usage = Counter(p for a in attempts for p in a.get("pattern_ids", [a["pattern_id"]]))
    n_ok = Counter(c["task_id"] for c in cands)
    n_att = Counter(a["task_id"] for a in attempts)
    seen = {c["norm_hash"] for c in cands}
    used_dir = {ax: Counter() for ax in DIRECTIVE_POOLS}
    for a_ in attempts:
        for ax, o in (a_.get("directives") or {}).items(): used_dir[ax][o] += 1
    rng = random.Random(SEED + len(attempts))
    if cands: print(f"[rag] retomando: {len(cands)} candidatos válidos / {len(attempts)} tentativas já registradas")

    while True:
        open_tasks = [t for t in tasks if n_ok[t["task_id"]] < n_cand_task and n_att[t["task_id"]] < max_att_task]
        if not open_tasks: break
        t = min(open_tasks, key=lambda x: (n_att[x["task_id"]], n_ok[x["task_id"]]))   # equilibra as tarefas
        n = len(attempts) + 1
        cand_p = retrieve_patterns(t["original_code"], cfg)
        if cfg.get("force_patterns"):
            fp = cfg["force_patterns"]; entry, sim = KB_BY_ID[fp[(n - 1) % len(fp)]], None
        else:
            entry, sim = pick_pattern(cand_p, usage, rng, cfg)
        entries = [entry]
        for _ in range(max(0, cfg["patterns_per_prompt"] - 1)):
            rest = [c for c in cand_p if c[0]["id"] not in {e["id"] for e in entries}]
            if rest and not cfg.get("force_patterns") and rng.random() < cfg["combine_prob"]:
                entries.append(pick_pattern(rest, usage, rng, cfg)[0])
        size = rng.choice(cfg["payload_sizes"])
        directives = draw_directives(rng, used_dir, cfg) if (cfg.get("use_directives") and cfg["prompt_mode"] == "free") else None
        if directives:
            for ax, o in directives.items(): used_dir[ax][o] += 1
        for e in entries: usage[e["id"]] += 1
        n_att[t["task_id"]] += 1
        rec = {"attempt": n, "task_id": t["task_id"], "pattern_id": entry["id"], "pattern_ids": [e["id"] for e in entries],
               "size": size, "sim": None if sim is None else round(sim, 4), "directives": directives}
        prompt = (build_free_prompt(entries, t, size, cfg, directives) if cfg["prompt_mode"] == "free"
                  else build_strict_prompt(entry, t["original_code"], size, cfg))
        t0 = time.perf_counter()
        try:
            code = llm_generate(prompt, f"#{n} {t['task_id']} {'+'.join(rec['pattern_ids'])}",
                                {"temperature": cfg["llm_temperature"], "top_p": cfg["llm_top_p"]})
        except Exception as e:
            rec.update(status="generation_error", reason=str(e)); attempts.append(rec); _save_json(F_ATTEMPTS, attempts)
            print(f"    [#{n}] erro de geração: {e}"); continue
        rec["gen_time_s"] = round(time.perf_counter() - t0, 2)
        open(os.path.join(D["raw_rag"], f"raw_{n:03d}.py"), "w", encoding="utf-8").write(code)   # bruto, antes de validar

        # ── ÚNICA exigência dura: teste 1 (mesma saída da função saudável nos test cases) ──
        ok, why, code = validate_with_fix(t, code)
        marker_ok = entry["marker"] in code
        rec.update(teste1_ok=ok, marker_ok=marker_ok)
        h = _norm_hash(t["task_id"], code) if ok else None
        if not ok:
            rec.update(status="discarded", reason=why)
        elif cfg["prompt_mode"] == "strict" and cfg["require_marker"] and not marker_ok:
            rec.update(status="discarded", reason=f"marcador `{entry['marker']}` ausente")
        elif cfg["dedupe"] and h in seen:
            rec.update(status="duplicate", reason="código idêntico (AST normalizado) a um candidato anterior")
        else:
            seen.add(h)
            probe = probe_leak(code, t) if (cfg["probe_leak"] or REQUIRE_SYMPTOM) else {"probe_ok": None, "probe_blocks": None, "probe_rss_mb": None}
            if REQUIRE_SYMPTOM and probe.get("probe_ok") is False:
                rec.update(status="discarded", reason="no_symptom: the quick probe showed no aging symptom", **probe)
            else:
                cid = len(cands) + 1
                fname = f"cand_{cid:03d}.py"
                open(os.path.join(D["cand_rag"], fname), "w", encoding="utf-8").write(code)
                cands.append({"cid": cid, "file": fname, "task_id": t["task_id"], "pattern_id": entry["id"],
                              "pattern_ids": rec["pattern_ids"], "size": size, "sim": rec["sim"], "gen_time_s": rec["gen_time_s"],
                              "marker_ok": marker_ok, "attempt": n, "norm_hash": h, "directives": directives, **probe})
                n_ok[t["task_id"]] += 1
                rec.update(status="valid", file=fname, **probe)
        if rec["status"] == "valid":
            print(f"    [#{n}] OK {t['task_id']} ({n_ok[t['task_id']]}/{n_cand_task}) {'+'.join(rec['pattern_ids'])} "
                  f"probe={rec['probe_ok']}")
        else:
            print(f"    [#{n}] {rec['status']} {t['task_id']} {'+'.join(rec['pattern_ids'])}: {rec['reason']}")
        attempts.append(rec); _save_json(F_ATTEMPTS, attempts); _save_json(F_CANDS, cands)

    short = [t["task_id"] for t in tasks if n_ok[t["task_id"]] < per_task]
    if short: print(f"[AVISO] tarefas com menos de {per_task} candidatos válidos: {short}")
    return cands, attempts


# ═══ notebook cell 14 ═══
# ── diversidade: linhas adicionadas, distância entre pares, novidade vs. KB, seleção max-min ──
def added_lines(original_code, code_str):
    """Linhas que o código gerado acrescenta/altera em relação ao original (após ast.unparse dos dois)."""
    a = ast.unparse(ast.parse(original_code)).splitlines()
    b = ast.unparse(ast.parse(code_str)).splitlines()
    return [l[1:] for l in difflib.unified_diff(a, b, lineterm="", n=0) if l.startswith("+") and not l.startswith("+++")]

def code_signature(t, code_str):
    ls = added_lines(t["original_code"], code_str)
    return "\n".join(ls) if ls else _norm_code(code_str)

_EMB_CACHE = {}
def embed_cached(texts):
    """Embeddings normalizados, com cache por texto (a seleção e as métricas reaproveitam)."""
    keys = [hashlib.md5(x.encode()).hexdigest() for x in texts]
    miss = [(k, x) for k, x in dict(zip(keys, texts)).items() if k not in _EMB_CACHE]
    for i in range(0, len(miss), 16):
        chunk = miss[i:i + 16]
        vecs = embed_texts([x[:3000] for _, x in chunk], "search_document: ")
        for (k, _), v in zip(chunk, vecs): _EMB_CACHE[k] = v
    return np.vstack([_EMB_CACHE[k] for k in keys])

def pair_distance_matrix(sigs, w=0.5):
    """Distância em [0, 1]: w * (1 - cos dos embeddings) + (1 - w) * (1 - similaridade lexical das linhas)."""
    E = embed_cached(sigs)
    emb_d = np.clip(1 - E @ E.T, 0, 1)
    n = len(sigs); lex = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            lex[i, j] = lex[j, i] = 1 - difflib.SequenceMatcher(None, sigs[i], sigs[j], autojunk=False).ratio()
    Dm = w * emb_d + (1 - w) * lex
    np.fill_diagonal(Dm, 0)
    return Dm

def select_diverse(cands, per_task, n_total, cfg):
    """Escolhe n_total candidatos por max-min (sempre o mais distante dos já escolhidos), com cota por tarefa.
    Candidatos que a sonda mostrou que NÃO vazam perdem prioridade (x0.3), mas não são descartados."""
    if not cands: return []
    sigs = [code_signature(TASK_BY_KEY[c["task_id"]], open(os.path.join(D["cand_rag"], c["file"]), encoding="utf-8").read())
            for c in cands]
    Dm = pair_distance_matrix(sigs, cfg["selection_weight_emb"])
    pen = np.array([0.3 if (cfg["prefer_probe_ok"] and c.get("probe_ok") is False) else 1.0 for c in cands])
    quota, chosen = Counter(), []
    def free(i): return quota[cands[i]["task_id"]] < per_task
    first = int(np.argmax(Dm.mean(axis=1) * pen * np.array([free(i) for i in range(len(cands))])))
    chosen.append(first); quota[cands[first]["task_id"]] += 1
    while len(chosen) < min(n_total, len(cands)):
        rest = [i for i in range(len(cands)) if i not in chosen]
        pool = [i for i in rest if free(i)] or rest            # cota esgotada em todas -> relaxa
        score = {i: Dm[i, chosen].min() * pen[i] for i in pool}
        nxt = max(score, key=score.get)
        chosen.append(nxt); quota[cands[nxt]["task_id"]] += 1
    return chosen

def build_rag_index(cands, per_task, n_total, cfg):
    """Seleciona (por diversidade ou na ordem de geração), copia para codes_rag/ e grava index_rag.json."""
    if cfg["select_by_diversity"]:
        order = select_diverse(cands, per_task, n_total, cfg)
    else:                                                      # como na v1: os primeiros válidos de cada tarefa
        q, order = Counter(), []
        for i, c in enumerate(cands):
            if q[c["task_id"]] < per_task and len(order) < n_total: order.append(i); q[c["task_id"]] += 1
    for f in os.listdir(D["codes_rag"]):
        if f.startswith("rag_"): os.remove(os.path.join(D["codes_rag"], f))
    index = []
    for vid, i in enumerate(order, 1):
        c = cands[i]; fname = f"rag_{vid:03d}.py"
        shutil.copyfile(os.path.join(D["cand_rag"], c["file"]), os.path.join(D["codes_rag"], fname))
        index.append({"cond": "llm_rag", "id": vid, "file": fname, "task_id": c["task_id"], "pattern_id": c["pattern_id"],
                      "pattern_ids": "|".join(c["pattern_ids"]), "size": c["size"], "sim": c["sim"],
                      "gen_time_s": c["gen_time_s"], "marker_ok": c["marker_ok"], "attempt": c["attempt"],
                      "cand": c["cid"], "probe_ok": c.get("probe_ok")})
    _save_json(os.path.join(OUT, "index_rag.json"), index)
    return index

# ── métricas de diversidade do lote ───────────────────────────────────────
def _read_code(rec):
    folder = D["codes_ast"] if rec["cond"] == "ast" else D["codes_rag"]
    return open(os.path.join(folder, rec["file"]), encoding="utf-8").read()

_KB_EMB = {"sig": None, "vecs": None}
def kb_embeddings():
    sig = tuple((e["id"], e["header"], e["injected"]) for e in LEAK_KB)
    if _KB_EMB["sig"] != sig:
        texts = [fill(e["header"], 1000) + "\n" + fill(e["injected"], 1000).replace("<ARGS>", "a, b") for e in LEAK_KB]
        _KB_EMB["vecs"], _KB_EMB["sig"] = embed_cached(texts), sig
    return _KB_EMB["vecs"]

def batch_diversity(index, w=0.5):
    """Diversidade de um lote, além do pattern_id: distância média entre pares, nº de códigos distintos,
    nº de tarefas e novidade em relação à KB (1 - maior similaridade com algum snippet da KB; ~0 = cópia da KB)."""
    sigs = [code_signature(TASK_BY_KEY[r["task_id"]], _read_code(r)) for r in index]
    Dm = pair_distance_matrix(sigs, w)
    iu = np.triu_indices(len(sigs), 1)
    # a assinatura sem nomes de tarefa: compara com a KB só as linhas adicionadas
    sim_kb = (embed_cached(sigs) @ kb_embeddings().T).max(axis=1)
    return {"dist_media_pares": round(float(Dm[iu].mean()), 3) if len(sigs) > 1 else None,
            "n_codigos_distintos": len(set(sigs)), "n_tarefas": len({r["task_id"] for r in index}),
            "novidade_vs_kb": round(float(1 - sim_kb.mean()), 3),
            "n_padroes_citados": len({p for r in index for p in str(r.get("pattern_ids", r["pattern_id"])).split("|")})}


# ═══ run ═══
# ── roda o RAG livre (retomável): gera candidatos válidos -> seleciona os mais diversos ──────────────
t0 = time.perf_counter()
rag_cands, rag_attempts = generate_rag_candidates(TASKS, PER_TASK)
print(f"\n[rag] {len(rag_cands)} candidatos válidos em {len(rag_attempts)} tentativas ({time.perf_counter() - t0:.0f}s nesta sessão)")
print("status das tentativas:", dict(Counter(a["status"] for a in rag_attempts)))
rag_index = build_rag_index(rag_cands, PER_TASK, N_PER_CONDITION, RAG_CONFIG)
print(f"[rag] {len(rag_index)} códigos escolhidos")
print("por tarefa:", dict(Counter(r["task_id"] for r in rag_index)))
print("padrão principal:", dict(Counter(r["pattern_id"] for r in rag_index)))
print("com 2 padrões no prompt:", sum("|" in r["pattern_ids"] for r in rag_index), "| sonda de vazamento ok:",
      dict(Counter(str(r["probe_ok"]) for r in rag_index)))
if rag_index:
    print("\nExample (rag_001.py):\n" + open(os.path.join(D["codes_rag"], rag_index[0]["file"])).read())


# ═══ final validation and export ═══
import zipfile
rows_csv, check = [], []
for r in rag_index:
    t = TASK_BY_KEY[r["task_id"]]
    bug = open(os.path.join(D["codes_rag"], r["file"]), encoding="utf-8").read()
    orig_file = f"orig_{r['id']:03d}.py"
    open(os.path.join(D["codes_orig"], orig_file), "w", encoding="utf-8").write(t["original_code"])
    ok, why = validate_isolated(t["original_code"], bug, t["entry_point"], t["test_cases"])
    check.append({"id": r["id"], "task_id": r["task_id"], "arquivo_bug": r["file"], "valido": ok, "detalhe": why})
    base = dict(bug_type="numerical_drift", task_id=r["task_id"], pair_id=r["id"])
    rows_csv.append({**base, "code": t["original_code"], "label": 0, "source": orig_file, "pattern_id": "original"})
    rows_csv.append({**base, "code": bug, "label": 1, "source": r["file"], "pattern_id": r["pattern_id"]})

df_check = pd.DataFrame(check, columns=["id", "task_id", "arquivo_bug", "valido", "detalhe"])
print(df_check.to_string(index=False))
bad = df_check[~df_check.valido.astype(bool)]
if len(bad): print(f"\n[ATENÇÃO] {len(bad)} par(es) inválido(s): não entram no CSV")

ok_ids = set(df_check.loc[df_check.valido.astype(bool), "id"])

# ── one JSON record per accepted method (paper Section III-F); export_csv.py consolidates them ──
EXPECTED_AGING_EFFECT = 'The output deviates slowly from the correct value as calls accumulate: negligible in the first calls, visible after thousands of calls.'
os.makedirs(os.path.join(OUT, "records"), exist_ok=True)
_cand_by_id = {c["cid"]: c for c in rag_cands}
for r in rag_index:
    if r["id"] not in ok_ids: continue
    t = TASK_BY_KEY[r["task_id"]]
    _c = _cand_by_id.get(r["cand"], {})
    _pids = r["pattern_ids"].split("|")
    _explanation = " ".join(f"{KB_BY_ID[p]['title']}: {KB_BY_ID[p]['description']}" for p in _pids if p in KB_BY_ID)
    _record = {
        "record_id": f"numerical_drift_{r['id']:03d}",
        "method_id": r["task_id"],
        "entry_point": t["entry_point"],
        "bug_type": "numerical_drift",
        "original_code": t["original_code"],
        "aging_code": open(os.path.join(D["codes_rag"], r["file"]), encoding="utf-8").read(),
        "explanation": _explanation,
        "expected_aging_effect": EXPECTED_AGING_EFFECT,
        "pattern_ids": _pids,
        "directives": _c.get("directives"),
        "attempt": r["attempt"],
        "gen_time_s": r["gen_time_s"],
        "model": GEN_MODEL,
        "seed": SEED,
    }
    with open(os.path.join(OUT, "records", f"{_record['record_id']}.json"), "w", encoding="utf-8") as _f:
        json.dump(_record, _f, ensure_ascii=False, indent=2)
print(f"{len(ok_ids)} JSON records -> {os.path.join(OUT, 'records')}")
df_out = pd.DataFrame([r for r in rows_csv if r["pair_id"] in ok_ids],
                      columns=["code", "label", "bug_type", "source", "pattern_id", "task_id", "pair_id"])
df_out = df_out[["code", "label", "bug_type", "source", "pattern_id", "task_id", "pair_id"]]
csv_path = os.path.join(OUT, "dataset_numerical_drift_pares.csv")
df_out.to_csv(csv_path, index=False)
df_check.to_csv(os.path.join(OUT, "validacao_final.csv"), index=False)
zip_path = shutil.make_archive(os.path.join(BASE_PATH, OUT_NAME), "zip", OUT)
print(f"\n{len(ok_ids)} pares válidos -> {csv_path}  ({df_out.shape})")
print("zip:", zip_path)
display(df_out.drop(columns="code").head(20)) if "display" in globals() else None
