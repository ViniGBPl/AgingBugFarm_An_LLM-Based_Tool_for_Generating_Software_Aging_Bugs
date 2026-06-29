import os
import sys
import importlib
from json_to_csv import main as export_csv

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate")
BASE_PATH = os.environ.get("BASE_PATH", os.path.dirname(os.path.abspath(__file__)))

BUG_TYPES = {
    "1": ("Memory Leak",      "scripts.vazamento_memoria",   "generate_memory_leak_benchmark"),
    "2": ("File Leak",        "scripts.vazamento_arquivo",   "generate_file_leak_benchmark"),
    "3": ("Numerical Drift",  "scripts.vazamento_numerico",  "generate_numerical_drift_benchmark"),
    "4": ("Thread Leak",      "scripts.vazamento_thread",    "generate_thread_leak_benchmark"),
}

def clear():
    os.system("cls" if os.name == "nt" else "clear")

def print_header():
    print("=" * 55)
    print("     🧪 Benchmark Aging — Gerador de Bugs")
    print("=" * 55)

def ask_action():
    print("\nO que deseja fazer?")
    print("  [1] Gerar bugs e exportar CSV")
    print("  [2] Apenas gerar bugs (JSON)")
    print("  [3] Apenas exportar CSV (JSONs já existentes)")
    print()
    while True:
        choice = input("Opção: ").strip()
        if choice in ("1", "2", "3"):
            return choice
        print("  ❌ Digite 1, 2 ou 3.")

def ask_bug_types():
    print("\nQuais tipos de bug deseja gerar?")
    print("  [1] Memory Leak")
    print("  [2] File Leak")
    print("  [3] Numerical Drift")
    print("  [4] Thread Leak")
    print("  [5] Todos")
    print()

    choice = input("Opção (ex: 1 3 5): ").strip()

    if "5" in choice:
        return list(BUG_TYPES.keys())

    selected = [c for c in choice.split() if c in BUG_TYPES]
    if not selected:
        print("\n❌ Nenhuma opção válida selecionada.")
        sys.exit(1)

    return selected

def ask_limit():
    print("\nQuantos exemplos deseja gerar por tipo de bug?")
    print("  ⚠️  Mais exemplos = mais tempo de geração")
    print("  💡 Recomendado para testes: 5 a 10")
    print("  📦 Para benchmark completo: 30+")
    print()

    while True:
        raw = input("Quantidade (padrão: 10): ").strip()
        if raw == "":
            return 10
        if raw.isdigit() and int(raw) > 0:
            return int(raw)
        print("  ❌ Digite um número inteiro positivo.")

def confirm(selected_keys, limit):
    print("\n" + "-" * 55)
    print("Resumo do que será gerado:")
    for k in selected_keys:
        name, _, _ = BUG_TYPES[k]
        print(f"  • {name}: {limit} exemplos")
    print("-" * 55)
    answer = input("\nConfirmar e iniciar? [s/N]: ").strip().lower()
    return answer == "s"

def run_generator(module_path, func_name, limit):
    try:
        mod = importlib.import_module(module_path)
        func = getattr(mod, func_name)
        func(limit=limit)
    except Exception as e:
        print(f"\n❌ Erro ao executar {module_path}: {e}")

def main():
    clear()
    print_header()

    action = ask_action()

    # Só exportar CSV
    if action == "3":
        export_csv()
        return

    # Gerar bugs (com ou sem CSV depois)
    selected_keys = ask_bug_types()
    limit = ask_limit()

    if not confirm(selected_keys, limit):
        print("\nGeração cancelada.")
        sys.exit(0)

    print("\n🚀 Iniciando geração...\n")

    for k in selected_keys:
        name, module_path, func_name = BUG_TYPES[k]
        print(f"\n{'='*55}")
        print(f"  Gerando: {name}")
        print(f"{'='*55}")
        run_generator(module_path, func_name, limit)

    print("\n✅ Geração concluída!")
    print(f"   JSONs salvos em: {os.path.join(BASE_PATH, 'tasks')}")

    # Exportar CSV também
    if action == "1":
        export_csv()

if __name__ == "__main__":
    main()