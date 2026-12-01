"""AgingBugFarm LLM+RAG generation pipeline for file_leak.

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
OUT_NAME = _P.get("run_name", "file_leak")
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

# ── tarefas-base (várias funções do MBPP sanitized/test) ─────────────────
TASKS_CONFIG = {
    "n_tasks": 1 if TASK_ID else int(_P.get("n_tasks", N_PER_CONDITION)),   # base methods
    "anchor": None,              # sem âncora: todas as tarefas são sorteadas
    # as 29 funções que já aparecem no dataset unificado (v4): não repetir, para ganhar funções-base novas.
    # Para REUSAR as mesmas funções de outros tipos, esvazie esta lista (ou deixe só as que não quer).
    "exclude_task_ids": _P.get("exclude_task_ids", []),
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
    "payload_sizes": [1],           # não se aplica a arquivos (o prompt não menciona tamanho)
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
    "probe_leak": False,            # True = sonda rápida (conta o crescimento de descritores de arquivo) em cada candidato; só registra
    "probe_calls": 300,             # 300 chamadas já mostram o crescimento de fds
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
        if hv != bv:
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

def _probe_worker(code_str, entry, args_list, n, q):
    _dn = os.open(os.devnull, os.O_WRONLY); os.dup2(_dn, 1); os.dup2(_dn, 2)   # the tested program's prints/logs do not reach the terminal
    sys.stdout = open(os.devnull, "w"); sys.stderr = sys.stdout
    ns = {}
    try:
        exec(compile(code_str, "<probe>", "exec"), ns); fn = ns[entry]
    except Exception as e:
        q.put({"ok": False, "error": str(e)}); q.close(); q.join_thread(); os._exit(0)
    p = psutil.Process()
    gc.collect()
    t0, base, done = time.perf_counter(), p.num_fds(), 0
    for i in range(n):
        try: fn(*args_list[i % len(args_list)])
        except Exception: pass
        done = i + 1
        if p.num_fds() - base > 3000: break                       # trava de segurança
    q.put({"ok": True, "fds": p.num_fds() - base, "calls": done, "t": time.perf_counter() - t0})
    q.close(); q.join_thread()
    os._exit(0)

def probe_leak(code_str, t, n=None, timeout=90):
    """Roda `n` chamadas e vê se o nº de descritores de arquivo abertos cresce. probe_ok=None quando a sonda não conclui."""
    n = n or RAG_CONFIG["probe_calls"]
    none = {"probe_ok": None, "probe_fds": None}
    args_list = parse_args(t["test_cases"], t["entry_point"])
    q = mp.Queue(); p = mp.Process(target=_probe_worker, args=(code_str, t["entry_point"], args_list, n, q))
    p.start(); p.join(timeout)
    if p.is_alive():
        p.terminate(); p.join(5)
        if p.is_alive(): p.kill(); p.join()
        return none
    try: r = q.get(timeout=2)
    except Exception: return none
    if not r.get("ok"): return none
    return {"probe_ok": bool(r["fds"] >= 0.3 * r["calls"]), "probe_fds": int(r["fds"])}


# ═══ notebook cell 8 ═══
# ── escolha das tarefas-base ──────────────────────────────────────────────
# Critérios: uma única função top-level, sem print/input/random/sleep/open, todos os test cases parseáveis,
# e a função saudável roda sem exceção e rápido (cada código é executado 50 mil vezes).
def _task_probe_worker(code, entry, args_list, q):
    ns = {}
    try:
        exec(compile(code, "<task>", "exec"), ns); fn = ns[entry]
        t0 = time.perf_counter(); n = 0
        for _ in range(40):
            for a in args_list:
                fn(*a); n += 1
        q.put({"ok": True, "us": (time.perf_counter() - t0) / n * 1e6})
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
    {"id": "handle_list_append", "title": "File objects kept open in a global list",
     "description": "Every call opens a file (read-only, never closed) and appends the file object to a module-level list. The list keeps each file object reachable, so the operating-system file descriptors pile up until the process runs out of them.",
     "fits": "Any function. The simplest and most common file handle leak.",
     "header": "import os\n_leak_handles = []",
     "injected": "global _leak_handles\n_leak_handles.append(open(os.devnull, 'r'))",
     "marker": "_leak_handles"},
    {"id": "handle_dict_registry", "title": "Open handles registered in a global dict",
     "description": "A module-level registry (dict) receives a new entry on every call (key = current size or a call counter) whose value is a freshly opened file that is never closed or unregistered. Typical of per-request or per-session resources that are registered but never released.",
     "fits": "Any function; mimics a session, upload or stream registry.",
     "header": "import os\n_leak_registry = {}",
     "injected": "global _leak_registry\n_leak_registry[len(_leak_registry)] = open(os.devnull, 'r')",
     "marker": "_leak_registry"},
    {"id": "raw_fd_never_closed", "title": "Raw OS descriptors that are never closed",
     "description": "Every call obtains a raw OS-level descriptor (os.open, os.dup or os.pipe) and only its integer is stored, for example in a module-level list. There is no file object whose destructor could close it, so the descriptor stays open for the life of the process.",
     "fits": "Any function; mimics low-level code that forgets os.close.",
     "header": "import os\n_leak_fds = []",
     "injected": "global _leak_fds\n_leak_fds.append(os.open(os.devnull, os.O_RDONLY))",
     "marker": "_leak_fds"},
    {"id": "class_instance_handles", "title": "Helper class that opens a file in its constructor",
     "description": "A small helper class (a reader, spool, exporter or logger) opens a file inside __init__ and has no close method or context-manager exit that is ever called. Every call creates one more instance, kept in a module-level list or attached to a global object, so its handle stays open forever.",
     "fits": "Any function; mimics an object that owns a file and is never closed.",
     "header": "import os\n\nclass _LeakResource:\n    def __init__(self):\n        self._fh = open(os.devnull, 'r')\n\n_leak_instances = []",
     "injected": "global _leak_instances\n_leak_instances.append(_LeakResource())",
     "marker": "_LeakResource"},
    {"id": "lru_cached_handle", "title": "Open files cached by a key that changes on every call",
     "description": "A file is opened inside an unbounded cache (functools.lru_cache or a dict) keyed by something that is different on every call (a counter, a timestamp, an argument-derived id). Each cache entry owns an open file object that is never evicted or closed, so descriptors accumulate with the number of distinct keys.",
     "fits": "Any function; mimics per-key resource caches that are never evicted or closed.",
     "header": "import itertools\nimport os\nfrom functools import lru_cache\n_leak_counter = itertools.count()\n\n@lru_cache(maxsize=None)\ndef _leak_open(key):\n    return open(os.devnull, 'r')",
     "injected": "_leak_open(next(_leak_counter))",
     "marker": "_leak_open"},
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
    """Injeção determinística (sem LLM): header antes da função, injected como primeiras linhas do corpo."""
    tree = ast.parse(original_code)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef))
    names = [a.arg for a in fn.args.posonlyargs + fn.args.args] \
            + ([fn.args.vararg.arg] if fn.args.vararg else []) + [a.arg for a in fn.args.kwonlyargs]
    inj = fill(entry["injected"], size).replace("<ARGS>", ", ".join(names) or "None")
    fn.body[0:0] = ast.parse(inj).body
    tree.body[0:0] = ast.parse(fill(entry["header"], size)).body
    ast.fix_missing_locations(tree)
    return ast.unparse(tree)

print(f"KB: {len(LEAK_KB)} padrões ({len(USER_KB)} do usuário)")

# ═══ notebook cell 11 ═══
def add_pattern(id, title, description, fits, header, injected, marker, adapt=None, save=True):
    """Adiciona/substitui um padrão na KB. Use {SIZE}/{SIZE_SMALL}/<ARGS> nos textos de código."""
    e = {"id": id, "title": title, "description": description, "fits": fits,
         "header": header, "injected": injected, "marker": marker}
    if adapt: e["adapt"] = adapt
    global USER_KB
    USER_KB = [x for x in USER_KB if x["id"] != id] + [e]
    rebuild_kb()
    if save:
        with open(RAG_CONFIG["user_kb_path"], "w", encoding="utf-8") as f:
            json.dump(USER_KB, f, ensure_ascii=False, indent=2)
    print(f"padrão '{id}' registrado. KB agora tem {len(LEAK_KB)} padrões.")

def check_kb(size=1000):
    """Sanidade da KB: injeta cada padrão via AST na função-base e roda o teste 1 + marcador."""
    rows = []
    for e in LEAK_KB:
        miss = [k for k in REQUIRED_KEYS if not e.get(k)]
        if miss:
            rows.append({"id": e.get("id"), "ok": False, "detalhe": f"campos ausentes: {miss}"}); continue
        try:
            c = ast_inject(task["original_code"], e, size)
            ok, why = validate_isolated(task["original_code"], c, task["entry_point"], task["test_cases"])
            if ok and e["marker"] not in c: ok, why = False, "marcador não aparece no código injetado"
        except Exception as ex:
            ok, why = False, f"{type(ex).__name__}: {ex}"
        rows.append({"id": e["id"], "ok": ok, "detalhe": why})
    return pd.DataFrame(rows)

# Exemplo de padrão novo (descomente para testar):
# add_pattern("my_file_pattern", "Meu padrão", "Descrição para o LLM...", "Quando se aplica...",
#             header="import os\n_my_files = []",
#             injected="global _my_files\n_my_files.append(open(os.devnull, 'rb'))", marker="_my_files")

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

Rewrite the function below so that it contains a realistic FILE HANDLE LEAK: files are opened and never closed, so the number of open file descriptors keeps growing as the function is called thousands of times, while the function keeps returning exactly the same results as the original.

Below you get {n_patterns} reference mechanism{plural} retrieved from a knowledge base of real-world Python file handle leaks. {it_them_cap} only describe{s_verb} the IDEA of the leak. {code_note}Adapt, combine or reinterpret the idea so that it fits naturally into THIS function. You decide where the leak lives, how it is triggered, which names, helper functions or classes to use, and how it is disguised as ordinary code (a log writer, a spool file, a report exporter, a stream cache, a session registry...). Surprise us: avoid the most obvious version of the mechanism.

{patterns}
{directives}{extra}
Rules for the leaked files: open roughly one to a few new files per call and NEVER close them; open only `os.devnull` (read mode, e.g. `open(os.devnull, 'r')`, or `os.open(os.devnull, os.O_RDONLY)`), so nothing real is read or written on disk; keep every handle reachable (in a container, a cache, an object or a closure), otherwise CPython closes it when it is garbage collected and the leak disappears. Do not use `with` blocks around the leaked files, and do not call close(). The function must return promptly.

The only hard requirement: keep the original function name and its parameters, and do not change what the function returns (hidden tests compare the outputs). Output the complete Python code in a single ```python block.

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
SCENARIOS = ["financial transaction audit log", "IoT sensor ingestion pipeline", "e-commerce shopping cart service",
             "text / log parsing tool", "web session and request router", "game event loop and replay system",
             "image tile processing pipeline", "chat and notification service", "scientific measurement logger",
             "machine-learning feature cache", "file metadata indexer", "network packet monitor"]
SHAPES = ["a few inline statements inside the function", "a helper function called by the main function",
          "a small helper class with a couple of methods", "a decorator wrapped around the function",
          "a context manager used inside the function", "a closure / factory that keeps the state",
          "a module-level registry object with register/lookup helpers"]
SIZES_CODE = ["minimal: roughly 3-8 added lines", "moderate: roughly 10-25 added lines, including at least one branch (if/else)",
              "elaborate: roughly 25-50 added lines, including at least one branch and one loop or comprehension"]
ROUTES = ["a closure or default argument that captures a container of open files which keeps growing",
          "a generator or context-manager object that keeps its file open (suspended inside a `with` block, or an __exit__ that does not close)",
          "thread-local or context-local storage that accumulates open handles",
          "a cache keyed by the call arguments that returns open file objects and never evicts or closes them",
          "a module-level container (list, dict, set or deque) that holds open file objects and only grows",
          "a logging handler, callback or event-listener registry that keeps handlers holding open files",
          "raw OS-level descriptors (os.open, os.dup, os.pipe) whose integers are never closed",
          "a class attribute shared by all instances, filled by instances that open a file and never close it"]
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
            f"- Shape: implement the leak using {d['shape']}.\n"
            f"- Route: the leaked files come from {d['route']}.\n"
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
        ok, why = validate_isolated(t["original_code"], code, t["entry_point"], t["test_cases"])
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
    base = dict(bug_type="file_leak", task_id=r["task_id"], pair_id=r["id"])
    rows_csv.append({**base, "code": t["original_code"], "label": 0, "source": orig_file, "pattern_id": "original"})
    rows_csv.append({**base, "code": bug, "label": 1, "source": r["file"], "pattern_id": r["pattern_id"]})

df_check = pd.DataFrame(check, columns=["id", "task_id", "arquivo_bug", "valido", "detalhe"])
print(df_check.to_string(index=False))
bad = df_check[~df_check.valido.astype(bool)]
if len(bad): print(f"\n[ATENÇÃO] {len(bad)} par(es) inválido(s): não entram no CSV")

ok_ids = set(df_check.loc[df_check.valido.astype(bool), "id"])

# ── one JSON record per accepted method (paper Section III-F); export_csv.py consolidates them ──
EXPECTED_AGING_EFFECT = 'The number of open file descriptors grows with every call until the process limit is reached (Too many open files).'
os.makedirs(os.path.join(OUT, "records"), exist_ok=True)
_cand_by_id = {c["cid"]: c for c in rag_cands}
for r in rag_index:
    if r["id"] not in ok_ids: continue
    t = TASK_BY_KEY[r["task_id"]]
    _c = _cand_by_id.get(r["cand"], {})
    _pids = r["pattern_ids"].split("|")
    _explanation = " ".join(f"{KB_BY_ID[p]['title']}: {KB_BY_ID[p]['description']}" for p in _pids if p in KB_BY_ID)
    _record = {
        "record_id": f"file_leak_{r['id']:03d}",
        "method_id": r["task_id"],
        "entry_point": t["entry_point"],
        "bug_type": "file_leak",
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
csv_path = os.path.join(OUT, "dataset_file_leak_pares.csv")
df_out.to_csv(csv_path, index=False)
df_check.to_csv(os.path.join(OUT, "validacao_final.csv"), index=False)
zip_path = shutil.make_archive(os.path.join(BASE_PATH, OUT_NAME), "zip", OUT)
print(f"\n{len(ok_ids)} pares válidos -> {csv_path}  ({df_out.shape})")
print("zip:", zip_path)
display(df_out.drop(columns="code").head(20)) if "display" in globals() else None
