"""Сохранённые прогоны интерфейса. Полный аудит выполняется отдельным процессом."""

import fcntl
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values

from . import __version__
from .runner import run, save

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "output"


def write_state(folder, **state):
    with NamedTemporaryFile("w", encoding="utf-8", dir=folder, delete=False) as temp:
        json.dump(state, temp, ensure_ascii=False)
    Path(temp.name).replace(folder / "state.json")


def history(output=OUTPUT):
    runs = output / "runs"
    entries = list(runs.glob("*.json"))
    entries.extend(p.parent for p in (runs / "jobs").glob("*/state.json"))
    entries.sort(
        key=lambda p: (p / "state.json" if p.is_dir() else p).stat().st_mtime,
        reverse=True,
    )
    return entries + [
        p for p in (output / "bcc-audit.json", output / "sample.json") if p.exists()
    ]


def state_of(folder):
    return json.loads((folder / "state.json").read_text())


def result_path(entry):
    if entry.is_file():
        return entry
    status = state_of(entry)
    return entry / ("final.json" if status["phase"] == "done" else "preview.json")


def active(folder):
    with (folder / "worker.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def launch(name, payload, local, output=OUTPUT, *, quick=False):
    name = Path(name).name
    digest = hashlib.sha256(payload).hexdigest()
    config = {**dotenv_values(ROOT / ".env"), **os.environ}
    provider = config.get("SYN_PROVIDER", "openrouter" if config.get("OPENROUTER_API_KEY") else "gemini")
    model = config.get(f"{provider.upper()}_MODEL")
    for entry in history(output):
        if entry.is_file() and not quick:
            data = json.loads(entry.read_text())
            if (
                data.get("document") == name
                and data.get("sha256") == digest
                and data.get("version") == __version__
                and bool(data.get("incomplete_reason")) == local
                and (local or data.get("model") == model)
            ):
                return entry
    identity = json.dumps(
        [
            name,
            digest,
            "express" if quick else local,
            [provider, model] if not local else None,
            __version__,
        ]
    ).encode()
    folder = output / "runs" / "jobs" / hashlib.sha256(identity).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "submit.lock").open("a") as submission:
        fcntl.flock(submission, fcntl.LOCK_EX)
        if (folder / "state.json").exists():
            prev = state_of(folder)
            if prev["phase"] in ("done", "local") or active(folder):
                return folder
        source = folder / "input" / name
        source.parent.mkdir(exist_ok=True)
        source.write_bytes(payload)
        if not (folder / "preview.md").exists():
            preview = run(source, True)
            save(preview, folder / "preview.md")
        state = dict(name=name, quick=quick, phase="local" if local else "running")
        if local:
            write_state(folder, **state)
            return folder
        with (
            (folder / "worker.lock").open("a") as lock,
            (folder / "progress.log").open("w") as log,
        ):
            fcntl.flock(lock, fcntl.LOCK_EX)
            write_state(folder, **state)
            try:
                subprocess.Popen(
                    [sys.executable, "-u", "-m", "syn.jobs", str(folder)],
                    cwd=ROOT,
                    stdin=subprocess.DEVNULL,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    pass_fds=(lock.fileno(),),
                    start_new_session=True,
                )
            except OSError as exc:
                write_state(
                    folder, name=name, quick=quick, phase="failed", error=str(exc)
                )
    return folder


def worker(folder):
    status = state_of(folder)
    name = status["name"]
    quick = status.get("quick", False)
    try:
        from .express import express

        data = (express if quick else run)(folder / "input" / name)
        save(data, folder / "final.md")
        write_state(folder, name=name, quick=quick, phase="done")
    except Exception as exc:
        write_state(folder, name=name, quick=quick, phase="failed", error=str(exc))


if __name__ == "__main__":
    worker(Path(sys.argv[1]))
