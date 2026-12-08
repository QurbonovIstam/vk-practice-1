"""Один запуск: пайплайн -> демо schema evolution/time travel -> бенчмарк -> отчет.md."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
scale = sys.argv[1] if len(sys.argv) > 1 else "sf1"
steps = [
    ["run_pipeline.py", "--scale", scale, "--codec", "ZSTD"],
    ["demo_evolution_timetravel.py"],
    ["benchmark.py", "--scale", scale],
    ["make_report.py"],
]
for st in steps:
    print(f"\n######## {' '.join(st)} ########")
    r = subprocess.run([sys.executable, str(HERE / st[0]), *st[1:]])
    if r.returncode != 0:
        raise SystemExit(f"Шаг {st[0]} завершился с ошибкой ({r.returncode})")
print("\nГотово: results/ и отчет.md обновлены")
