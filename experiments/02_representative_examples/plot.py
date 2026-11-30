"""Gera os gráficos a partir de resultados/, no mesmo padrão da figura do artigo.

Saídas em figuras/:
  - os 6 painéis da Figura 2, com os MESMOS nomes de arquivo usados no main.tex
    (memory_leak_ram.jpeg, thread_leak_ram.jpeg, file_descriptor_leak_ram.jpeg,
     file_descriptor_leak_fd_count.jpeg, numerical_drift_ram.jpeg, numerical_drift_accumulated_error.jpeg)
  - <experimento>_todas_versoes.png : as 5 versões juntas (só para conferência)
  - valores_para_o_texto.txt        : os números que preenchem os [TODO] do artigo
"""
import glob
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter
import pandas as pd

import config

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, config.FIGURES_DIR)
os.makedirs(OUT, exist_ok=True)

NAME = {"memory_leak": "Memory Leak", "thread_leak": "Thread Leak",
        "file_leak": "File Descriptor Leak", "numerical_drift": "Numerical Drift"}
YLABEL = {"rss_mb": "RAM Usage (MB)", "threads": "Active Threads",
          "fds": "Open File Descriptors", "abs_error": "Accumulated Numerical Error"}

# painel do artigo -> (experimento, métrica)
PANELS = {
    "memory_leak_ram.jpeg": ("memory_leak", "rss_mb"),
    "thread_leak_ram.jpeg": ("thread_leak", "rss_mb"),
    "file_descriptor_leak_ram.jpeg": ("file_leak", "rss_mb"),
    "file_descriptor_leak_fd_count.jpeg": ("file_leak", "fds"),
    "numerical_drift_ram.jpeg": ("numerical_drift", "rss_mb"),
    "numerical_drift_accumulated_error.jpeg": ("numerical_drift", "abs_error"),
}

# posição da legenda por painel (o padrão é "upper left", como nos gráficos antigos)
LEGEND_LOC = {
    "numerical_drift_ram.jpeg": "lower right",
}

thousands = FuncFormatter(lambda x, _: f"{int(x):,}".replace(",", "."))   # 10.000, como nos gráficos antigos


def load(exp):
    files = sorted(glob.glob(os.path.join(HERE, config.RESULTS_DIR, exp, "*.csv")))
    return {os.path.splitext(os.path.basename(f))[0]: pd.read_csv(f) for f in files if not f.endswith("_resumo.csv")}


def panel(fname, exp, metric, runs):
    version = config.CHOSEN[exp]
    if "healthy" not in runs or version not in runs:
        print(f"  [faltando] {fname}: rode antes  python run_experiments.py {exp}")
        return None
    h, b = runs["healthy"], runs[version]
    n_iter = config.EXPERIMENTS[exp]["iterations"]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.plot(h["iteration"], h[metric], color="#2ca02c", lw=1.6, label="Healthy (original)")
    ax.plot(b["iteration"], b[metric], color="#ff4c4c", lw=1.6, label=f"With aging ({NAME[exp]})")
    legend_loc = "upper left"
    ax.set_xlabel(f"Iterations ({n_iter:,})".replace(",", "."))
    ax.set_ylabel(YLABEL[metric])
    ax.xaxis.set_major_formatter(thousands)
    ax.margins(y=0.08)
    ax.grid(alpha=.3); ax.legend(loc=LEGEND_LOC.get(fname, "upper left"), fontsize=8)
    fig.tight_layout(); fig.savefig(os.path.join(OUT, fname), dpi=300); plt.close(fig)
    stopped = b["iteration"].iloc[-1] < n_iter
    fails = int(b["failed_calls"].iloc[-1]) if "failed_calls" in b else 0
    first_fail_it = int(b.loc[b["failed_calls"] > 0, "iteration"].iloc[0]) if fails else None
    return (f"{fname}\n"
            f"  healthy : {h[metric].iloc[0]:.6g} -> {h[metric].iloc[-1]:.6g}\n"
            f"  aging   : {b[metric].iloc[0]:.6g} -> {b[metric].iloc[-1]:.6g}"
            f"   (pico {b[metric].max():.6g})"
            + (f"\n  chamadas que falharam: {fails} (primeira falha registrada até a iteração {first_fail_it:,})" if fails else "")
            + (f"\n  ATENÇÃO: a versão com bug parou na iteração {int(b['iteration'].iloc[-1]):,}"
               f" (trava de segurança ou crash) — ver resultados/{exp}/_resumo.csv" if stopped else ""))


def main():
    data = {e: load(e) for e in config.EXPERIMENTS}
    lines = []
    for fname, (exp, metric) in PANELS.items():
        r = panel(fname, exp, metric, data[exp])
        if r: lines.append(r); print("ok", fname)
    # extra útil para o texto do thread leak: nº de threads ativas
    tl = data.get("thread_leak", {})
    if config.CHOSEN["thread_leak"] in tl:
        t = tl[config.CHOSEN["thread_leak"]]
        lines.append(f"thread_leak (threads ativas): {t['threads'].iloc[0]} -> {t['threads'].iloc[-1]} (pico {t['threads'].max()})")
    with open(os.path.join(OUT, "valores_para_o_texto.txt"), "w", encoding="utf-8-sig") as f:
        f.write("\n\n".join(lines) + "\n")

    # conferência: todas as versões juntas
    for exp, runs in data.items():
        if not runs: continue
        metric = config.EXPERIMENTS[exp]["metric"]
        fig, ax = plt.subplots(figsize=(7, 4.2))
        for name, df in runs.items():
            ax.plot(df["iteration"], df[metric], lw=2.2 if name == "healthy" else 1.2,
                    color="k" if name == "healthy" else None, label=name)
        ax.set_title(f"{NAME[exp]}: all versions"); ax.set_xlabel("Iterations"); ax.set_ylabel(YLABEL[metric])
        ax.xaxis.set_major_formatter(thousands); ax.grid(alpha=.3); ax.legend(fontsize=7)
        fig.tight_layout(); fig.savefig(os.path.join(OUT, f"{exp}_todas_versoes.png"), dpi=150); plt.close(fig)
    print(f"\nFiguras e valores_para_o_texto.txt salvos em {OUT}")


if __name__ == "__main__":
    main()
