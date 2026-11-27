"""Проверка сохранённого аудита относительно разметки банковского примера."""
from contextlib import redirect_stdout
import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from syn.core import normalize, parse
from syn.models import AuditResult

EXPECTED = [
    ("F-02", "F-03"), ("F-07", "F-08"), ("F-02", "API-02"),
    ("F-01", "AC-03"), ("F-08", "API-03"), ("F-08", "AC-04"),
]


def evaluate_bank(source, report):
    data = json.loads(report.read_text())
    AuditResult.model_validate(data)
    if hashlib.sha256(source.read_bytes()).hexdigest() != data["sha256"]:
        raise ValueError("Хеш отчёта не соответствует проверяемому PDF")
    blocks = {b["id"]: b for b in parse(source)}
    rows = {r["id"]: r for r in data["requirements"]}
    for row in rows.values():
        block = blocks[row["source_id"]]
        if row["location"] != block["location"] or normalize(row["quote"]) not in normalize(block["text"]):
            raise ValueError(f"Источник не воспроизводится: {row['id']}")
    pairs = []
    for a, b in EXPECTED:
        hits = []
        for d in data["defects"]:
            labels = {rows[k]["original_id"] for k in d["ids"]}
            if labels == {a, b}:
                hits.append(dict(id=d["id"], status=d["status"], reason=d["reason"]))
        questions = [f["question"] for f in data["global_checks"] if f.get("verdict") == "uncertain"
                     and {rows[k]["original_id"] for k in f["ids"]} == {a, b}]
        pairs.append(dict(requirements=[a, b], findings=hits, questions=questions))
    return dict(model=data["model"], execution=data["execution_status"],
                sha256=data["sha256"], source_blocks=len(blocks),
                numbered_requirements=len({r["original_id"] for r in rows.values() if r["original_id"]}),
                validated_quotes=len(rows), quality_matrix=Counter(c["status"] for c in data["quality_matrix"]),
                pairs=pairs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("report", type=Path)
    args = cli.parse_args()
    with redirect_stdout(sys.stderr):
        result = evaluate_bank(args.source, args.report)
    print(json.dumps(result, ensure_ascii=False, indent=2))
