import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import BoundedSemaphore

from dotenv import load_dotenv

from .analysis import enrich, local_audit
from .core import OpenRouter, audit, parse, report
from .review import verify
from .models import AuditResult
from .visual_report import visual_report
from .pdf_evidence import attach_pdf_evidence
from .concurrency import audit_worker_count


class Gemini(OpenRouter):
    endpoint = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    prefix = "GEMINI"


class LocalModel(OpenRouter):
    """OpenAI-совместимый llama-server на loopback, без внешних учётных данных."""
    endpoint = "http://127.0.0.1:18089/v1/chat/completions"
    prefix = "LOCAL"
    supports_json_schema = True
    def __init__(self, key, model):
        super().__init__(key, model)
        self._slots = BoundedSemaphore(audit_worker_count(self))

    def ask(self, instructions, payload, *, schema=None, max_tokens=None):
        with self._slots:
            return super().ask(instructions, payload, schema=schema, max_tokens=max_tokens)


def provider():
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    name = os.getenv("SYN_PROVIDER", "openrouter" if os.getenv("OPENROUTER_API_KEY") else "gemini")
    if name == "local":
        model = os.getenv("LOCAL_MODEL")
        if not model:
            raise ValueError("Укажите LOCAL_MODEL — имя загруженной модели")
        return LocalModel("local", model)
    if name == "gemini":
        return Gemini(os.getenv("GEMINI_API_KEY"), os.getenv("GEMINI_MODEL"))
    if name != "openrouter":
        raise ValueError("SYN_PROVIDER должен быть local, gemini или openrouter")
    return OpenRouter(os.getenv("OPENROUTER_API_KEY"), os.getenv("OPENROUTER_MODEL"))


def run(path, local=False, progress=None):
    progress = progress or (lambda percent, stage: None)
    original_digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    progress(8, "Чтение и разбор документа")
    if local:
        data = local_audit(path)
    else:
        llm = provider()
        data = audit(path, llm, progress=progress)
        if getattr(llm, "supports_json_schema", False):
            # Keep findings as review candidates on the local model; citations are
            # still checked against source text, while the second model pass is
            # reserved for faster hosted models.
            progress(91, "Проверка завершена; смысловые замечания помечены для разбора")
        else:
            data["global"] = verify(data["global"], data["requirements"], llm, parse(path),
                                    progress=lambda done, total: progress(
                                        86 + round(5 * done / total),
                                        f"Перепроверка замечаний · {done}/{total} частей"))
    progress(92, "Проверка источников и расчёт статистики")
    result = enrich(data, path)
    result = attach_pdf_evidence(path, result)
    AuditResult.model_validate(result)
    if result["sha256"] != original_digest:
        raise ValueError("Документ изменился во время проверки. Повторите прогон.")
    progress(97, "Формирование отчёта")
    return result


def save(data, target):
    AuditResult.model_validate(data)
    target = Path(target)
    if target.suffix.lower() != ".md":
        raise ValueError("Укажите файл отчёта с расширением .md")
    target.parent.mkdir(parents=True, exist_ok=True)
    for path, body in [
        (target.with_suffix(".json"), json.dumps(data, ensure_ascii=False, indent=2)),
        (target, report(data)),
        (target.with_suffix(".html"), visual_report(data)),
    ]:
        with NamedTemporaryFile(
            "w", dir=target.parent, encoding="utf-8", delete=False
        ) as tmp:
            tmp.write(body)
        Path(tmp.name).replace(path)
