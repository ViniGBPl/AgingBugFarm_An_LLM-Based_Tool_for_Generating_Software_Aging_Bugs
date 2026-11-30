"""Roda UMA versão (saudável ou com bug) em um processo separado e grava as métricas em CSV.

Uso (chamado pelo run_experiments.py):
    python run_one.py <experimento> <arquivo.py> <saida.csv>
"""
import csv
import importlib.util
import os
import sys
import threading
import time

import psutil

import config


def load_function(path, entry):
    spec = importlib.util.spec_from_file_location(f"mod_{abs(hash(path))}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, entry)


def open_fds(proc):
    # Linux/macOS: descritores de arquivo; Windows: handles do processo
    return proc.num_fds() if hasattr(proc, "num_fds") else proc.num_handles()


def main():
    exp_name, code_path, out_csv = sys.argv[1], sys.argv[2], sys.argv[3]
    exp = config.EXPERIMENTS[exp_name]
    folder = exp["folder"]
    entry, inputs, n_iter = exp["entry"], exp["inputs"], exp["iterations"]

    if exp_name == "thread_leak" and getattr(config, "THREAD_STACK_KB", None):
        threading.stack_size(config.THREAD_STACK_KB * 1024)   # ambiente de execução; o código do bug não muda
    fn = load_function(code_path, entry)
    ref_fn = load_function(os.path.join(folder, "healthy.py"), entry)   # referência para o erro numérico
    proc = psutil.Process()
    step = max(1, n_iter // config.SAMPLES)

    f = open(out_csv, "w", newline="", encoding="utf-8")
    w = csv.writer(f)
    w.writerow(["iteration", "elapsed_s", "rss_mb", "threads", "fds", "abs_error", "rel_error", "failed_calls"])

    failed = 0
    first_fail = None

    def sample(i, t0, abs_err, rel_err):
        w.writerow([i, round(time.perf_counter() - t0, 3), round(proc.memory_info().rss / 2**20, 3),
                    threading.active_count(), open_fds(proc), abs_err, rel_err, failed])
        f.flush()   # se o processo morrer (ex.: estouro de threads), o que já foi medido fica salvo

    t0 = time.perf_counter()
    sample(0, t0, 0.0, 0.0)
    status = "ok"
    for i in range(1, n_iter + 1):
        args = inputs[(i - 1) % len(inputs)]
        # Se o recurso se esgota (ex.: o sistema não cria mais threads), a chamada falha.
        # Registramos a falha e seguimos até completar todas as iterações, como um serviço que continua no ar.
        try:
            out = fn(*args)
        except Exception as e:
            failed += 1
            out = None
            if first_fail is None:
                first_fail = (i, f"{type(e).__name__}: {e}")
        if i % step == 0 or i == n_iter:
            abs_err = rel_err = 0.0
            if out is not None and exp["metric"] in ("abs_error", "rel_error"):
                ref = ref_fn(*args)
                abs_err = abs(out - ref)
                rel_err = abs_err / abs(ref) if ref else 0.0
            sample(i, t0, abs_err, rel_err)
            # cada trava só vale para o seu experimento (no Windows, threads também contam como handles)
            if exp_name == "thread_leak" and threading.active_count() > config.MAX_THREADS:
                status = f"parou: mais de {config.MAX_THREADS} threads"; break
            if proc.memory_info().rss / 2**20 > config.MAX_RSS_MB:
                status = f"parou: mais de {config.MAX_RSS_MB} MB de RAM"; break
            if exp_name == "file_leak" and open_fds(proc) > config.MAX_FDS:
                status = f"parou: mais de {config.MAX_FDS} descritores"; break
    f.close()
    if first_fail and status == "ok":
        status = f"ok, {failed} chamadas falharam a partir da iteração {first_fail[0]} ({first_fail[1][:60]})"
    print(status, flush=True)
    os._exit(0)   # threads presas (thread leak) não deixam o processo terminar normalmente


if __name__ == "__main__":
    main()
