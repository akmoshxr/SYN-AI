"""Оценка на одинаковых заданиях с повторным использованием общего LLM-прохода."""

import argparse
import json
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from syn.analysis import enrich
from syn.core import audit
from syn.review import verify
from syn.runner import provider, run


def evaluate_case(case, modes):
    expected = {tuple(sorted(g)) for g in case["expected"]}
    result = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "case.md"
        path.write_text(case["text"])
        base = None
        llm = provider() if any(m != "local" for m in modes) else None
        for mode in modes:
            if mode == "baseline":
                response = llm.ask(
                    'Проверь ТЗ как аналитик. Верни JSON {"findings":[{"ids":["R-1","R-2"]}]}. '
                    "Одно замечание на проблему. Укажи все и только участвующие исходные ID.",
                    case["text"],
                )
                found = {tuple(sorted(f["ids"])) for f in response["findings"]}
            else:
                if mode == "local":
                    data = run(path, True)
                else:
                    if base is None:
                        base = audit(path, llm)
                    data = deepcopy(base)
                    if mode == "hybrid":
                        data["global"] = verify(
                            data["global"], data["requirements"], llm
                        )
                        data = enrich(data, path)
                ids = {i["id"]: i["original_id"] for i in data["requirements"]}
                findings = data.get("defects")
                if findings is None:
                    findings = data["global"] + [
                        dict(ids=[i["id"]])
                        for i in data["individual"]
                        if i["status"] == "defect"
                    ]
                found = {tuple(sorted(ids[i] for i in f["ids"])) for f in findings}
            result[mode] = (
                len(found & expected),
                len(found - expected),
                len(expected - found),
            )
    return result


def evaluate(modes):
    cases = json.loads(Path(__file__).with_name("cases.json").read_text())
    with ThreadPoolExecutor(max_workers=2) as pool:
        rows = list(pool.map(lambda c: evaluate_case(c, modes), cases))
    scores = []
    for mode in modes:
        tp, fp, fn = map(sum, zip(*(r[mode] for r in rows)))
        scores.append(
            dict(
                mode=mode,
                documents=len(cases),
                TP=tp,
                FP=fp,
                FN=fn,
                precision=tp / (tp + fp) if tp + fp else None,
                recall=tp / (tp + fn) if tp + fn else None,
                F1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            )
        )
    return scores


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument(
        "modes", nargs="+", choices=["local", "baseline", "pipeline", "hybrid"]
    )
    scores = evaluate(cli.parse_args().modes)
    dest = ROOT / "output" / "benchmark.json"
    dest.parent.mkdir(exist_ok=True)
    dest.write_text(json.dumps(scores, ensure_ascii=False, indent=2))
    print(dest.read_text())
