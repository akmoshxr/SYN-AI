import argparse
import sys
from pathlib import Path

from .runner import run, save
from .reporting import READINESS


def main():
    cli = argparse.ArgumentParser(description="SYN.AI · аудит требований")
    cli.add_argument("input", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument(
        "--local", action="store_true", help="Предварительная проверка без модели"
    )
    args = cli.parse_args()
    if args.input.resolve() in (
        args.output.resolve(),
        args.output.with_suffix(".json").resolve(),
    ):
        cli.error("Исходный файл и отчёт должны различаться")
    try:
        result = run(args.input, args.local)
        save(result, args.output)
        label = READINESS.get(result["summary"]["readiness"], "Аудит завершён")
        print(label, args.output)
    except Exception as error:
        print(f"Аудит прерван: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
