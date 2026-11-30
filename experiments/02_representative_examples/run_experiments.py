"""Roda todos os experimentos (saudável + 5 versões com bug de cada tipo), cada um em um processo separado.

Uso:
    python run_experiments.py                    # todos os experimentos
    python run_experiments.py file_leak          # só um (ou vários, separados por espaço)
"""
import csv
import glob
import os
import subprocess
import sys
import time

import config

HERE = os.path.dirname(os.path.abspath(__file__))


def run(exp_name):
    exp = config.EXPERIMENTS[exp_name]
    folder = os.path.join(HERE, exp["folder"])
    files = sorted(glob.glob(os.path.join(folder, "*.py")), key=lambda p: (not p.endswith("healthy.py"), p))
    out_dir = os.path.join(HERE, config.RESULTS_DIR, exp_name)
    os.makedirs(out_dir, exist_ok=True)
    summary = []
    print(f"\n=== {exp_name} ({exp['iterations']:,} iterações, {len(files)} versões) ===")
    for path in files:
        name = os.path.splitext(os.path.basename(path))[0]
        out_csv = os.path.join(out_dir, f"{name}.csv")
        t0 = time.time()
        try:
            r = subprocess.run([sys.executable, os.path.join(HERE, "run_one.py"), exp_name, path, out_csv],
                               cwd=HERE, capture_output=True, text=True, timeout=config.TIMEOUT_S)
            status = (r.stdout.strip().splitlines() or ["?"])[-1] if r.returncode == 0 else \
                     f"crash (código {r.returncode}): {r.stderr.strip().splitlines()[-1] if r.stderr.strip() else ''}"
        except subprocess.TimeoutExpired:
            status = f"timeout ({config.TIMEOUT_S}s)"
        rows = list(csv.DictReader(open(out_csv, encoding="utf-8"))) if os.path.exists(out_csv) else []
        last = rows[-1] if rows else {}
        summary.append({"versao": name, "status": status, "iteracoes": last.get("iteration", 0),
                        "metrica": exp["metric"], "inicio": rows[0][exp["metric"]] if rows else "",
                        "fim": last.get(exp["metric"], ""), "tempo_s": round(time.time() - t0, 1)})
        print(f"  {name:45s} {status:35s} {exp['metric']}: {summary[-1]['inicio']} -> {summary[-1]['fim']}")
    with open(os.path.join(out_dir, "_resumo.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys())); w.writeheader(); w.writerows(summary)


if __name__ == "__main__":
    names = sys.argv[1:] or list(config.EXPERIMENTS)
    for n in names:
        run(n)
    print("\nPronto. Agora rode: python plot.py")
