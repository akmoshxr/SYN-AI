import json
from pathlib import Path

import streamlit as st

from syn.visual_report import visual_report
from syn.core import report
from syn.jobs import active, history, launch, result_path, state_of

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="SYN.AI · Аудит требований", page_icon="◈", layout="wide")
st.sidebar.title("SYN.AI")
page = st.sidebar.radio(
    "Рабочее пространство",
    [
        "Обзор",
        "Новый аудит",
        "Матрица качества",
        "Доказательства",
        "Сценарии",
        "Уточнения",
        "Отчёты",
        "Benchmark",
    ],
)
archive = ROOT / "output" / "runs"
archive.mkdir(parents=True, exist_ok=True)
files = history()
entries = {p.relative_to(ROOT / "output").as_posix(): p for p in files}
requested = st.query_params.get("run")
if pending := st.session_state.pop("open_result", None):
    st.session_state["selected_run"] = pending
if "selected_run" not in st.session_state and requested in entries:
    st.session_state["selected_run"] = requested


def label(key):
    path = entries[key]
    if path.is_file():
        return path.stem
    status = state_of(path)
    phase = {
        "running": "проверяется",
        "done": "экспресс" if status.get("quick") else "полный",
        "local": "предварительный",
        "failed": "сохранён предварительный",
    }[status["phase"]]
    return f"{status['name']} · {phase}"


choice = (
    st.sidebar.selectbox(
        "Сохранённый прогон", list(entries), key="selected_run", format_func=label
    )
    if files
    else None
)
entry = entries.get(choice)
if choice and requested != choice:
    st.query_params["run"] = choice
selected = result_path(entry) if entry else None
data = json.loads(selected.read_text()) if selected else None


def perform(upload, local, previous=None, quick=False):
    try:
        entry = launch(upload.name, upload.getvalue(), local, quick=quick)
        key = entry.relative_to(ROOT / "output").as_posix()
        if previous:
            st.session_state["comparison"] = (key, previous["summary"])
        st.session_state["open_result"] = key
        st.rerun()
    except Exception as exc:
        st.error(f"Не удалось прочитать документ. {exc}")


def download_result():
    st.download_button(
        "Скачать сохранённый отчёт",
        selected.with_suffix(".md").read_bytes(),
        Path(data["document"]).stem + "-аудит.md",
        key="saved_download",
    )


if (
    entry
    and entry.is_dir()
    and selected.name == "preview.json"
    and state_of(entry)["phase"] != "local"
):

    @st.fragment(run_every="4s")
    def show_progress():
        status = state_of(entry)
        if status["phase"] == "done":
            st.rerun()
        if status["phase"] == "failed" or not active(entry):
            st.warning(
                "Предварительный отчёт сохранён. Аудит с моделью остановился. "
                + status.get("error", "")
            )
            if st.button("Повторить аудит с моделью"):
                source = entry / "input" / status["name"]
                launch(
                    source.name,
                    source.read_bytes(),
                    False,
                    quick=status.get("quick", False),
                )
                st.rerun()
        else:
            log = entry / "progress.log"
            lines = log.read_text(errors="replace").splitlines() if log.exists() else []
            st.info(
                "Предварительный отчёт сохранён. Проверка с моделью идёт в фоне. "
                + (lines[-1] if lines else "Запуск модели…")
            )

    show_progress()

if page == "Новый аудит":
    st.title("Новый аудит")
    upload = st.file_uploader("Техническое задание", type=["md", "txt", "pdf", "docx"])
    mode = st.radio(
        "Режим",
        [
            "Экспресс-аудит с ИИ",
            "Полный аудит с LLM",
            "Локальная предварительная проверка",
        ],
    )
    st.caption(
        "Экспресс-аудит ищет основные проблемы и перепроверяет замечания. Полный аудит дополнительно оценивает каждое требование по 10 критериям. Оба режима передают текст выбранному в настройках серверному провайдеру."
    )
    if st.button("Проверить документ", type="primary", disabled=upload is None):
        perform(upload, mode.startswith("Локальная"), quick=mode.startswith("Экспресс"))
    if data:
        st.subheader(
            "Экспресс-аудит завершён"
            if data.get("mode") == "express"
            else "Сохранённый результат"
        )
        st.write(
            data["document"],
            "·",
            len(data["requirements"]),
            "требований ·",
            len(data["defects"]),
            "замечаний",
        )
        download_result()
        for finding in data["defects"][:3]:
            st.markdown("**" + finding["type"] + "**")
            st.write(finding["reason"])
        if not data["defects"]:
            st.write("В выполненных проверках замечаний не найдено.")
elif page == "Benchmark":
    st.title("Сравнение качества")
    path = ROOT / "output" / "benchmark.json"
    if path.exists():
        st.caption(
            "Открытый синтетический набор. Совпадение измеряется по набору исходных ID; разные причины с одинаковыми ID объединяются."
        )
        st.dataframe(json.loads(path.read_text()), hide_index=True)
        st.download_button(
            "Скачать результаты сравнения", path.read_bytes(), "benchmark.json"
        )
    else:
        st.info("Результаты появятся после запуска benchmark/evaluate.py.")
elif not data:
    st.title("Аудит требований")
    st.info("Загрузите документ в разделе «Новый аудит».")
elif page == "Обзор":
    st.caption("SYN.AI  /  РАБОЧЕЕ ПРОСТРАНСТВО")
    st.title("Аудит требований")
    st.subheader(data["document"])
    st.write(
        "Экспресс-аудит завершён"
        if data.get("mode") == "express"
        else data["summary"]["readiness"]
    )
    download_result()
    cols = st.columns(3)
    for col, label, value in zip(
        cols,
        ["Требования", "Замечания", "Подтверждено в модели"],
        [
            len(data["requirements"]),
            len(data["defects"]),
            data["summary"]["by_status"].get("verified_defect", 0),
        ],
    ):
        col.metric(label, value, border=True)
    st.subheader("Приоритетные замечания")
    ranking = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    for d in sorted(data["defects"], key=lambda x: ranking[x["severity"]])[:5]:
        st.markdown("**" + d["id"] + " · " + d["type"] + "**")
        st.write(d["reason"])
    if data["defects"]:
        with st.expander("Распределение замечаний"):
            from collections import Counter

            st.bar_chart(
                dict(Counter(d["type"] for d in data["defects"])), horizontal=True
            )
    with st.expander("Оценить возможную экономию"):
        st.caption("Сценарный расчёт по вашим предположениям.")
        count = st.number_input("Предотвращённые дефекты", min_value=0, value=0)
        late = st.number_input(
            "Часов на исправление после разработки", min_value=0.0, value=10.0
        )
        early = st.number_input("Часов на исправление в ТЗ", min_value=0.0, value=2.0)
        cost = st.number_input("Стоимость рабочего часа, ₸", min_value=0, value=10000)
        st.metric("Расчётная разница затрат", f"{count * (late - early) * cost:,.0f} ₸")
    if data.get("incomplete_reason"):
        st.info(data["incomplete_reason"])
elif page == "Матрица качества":
    st.title(page)
    ids = st.multiselect("Требования", [r["id"] for r in data["requirements"]])
    import pandas as pd

    from syn.reporting import BASIS, STATUS

    chosen = [r for r in data["individual"] if not ids or r["id"] in ids]
    frame = pd.DataFrame(chosen)
    frame["оценка"] = frame["status"].map(STATUS)
    st.dataframe(
        frame.pivot(index="criterion", columns="id", values="оценка").rename_axis(
            "Критерий"
        )
    )
    with st.expander("Обоснования оценок"):
        frame["Метод"] = [BASIS.get(i.get("basis"), "—") for i in chosen]
        st.dataframe(frame[["id", "criterion", "оценка", "Метод", "reason"]], hide_index=True)
    if data.get("analysis_diagnostics"):
        with st.expander("Проверка пересказов модели"):
            for d in data["analysis_diagnostics"]:
                st.write(d["id"], "· пересказ заменён исходной цитатой, дополнительные числа:", ", ".join(d["values"]))
    with st.expander("Реестр и источники"):
        st.dataframe(data["requirements"], hide_index=True)
elif page == "Доказательства":
    st.title(page)
    for d in data["defects"]:
        with st.expander(d["id"] + " · " + d["type"] + " · " + d["severity"]):
            st.write(d["status"], d["reason"])
            for e in d["evidence"]:
                st.caption(e["id"] + " · " + e["location"])
                st.text(e["quote"])
    if not data["defects"]:
        st.info("Замечаний не зарегистрировано.")
elif page == "Сценарии":
    st.title(page)
    if not data["scenarios"]:
        st.info("Для этого прогона сценариев нет.")
    for s in data["scenarios"]:
        st.subheader(" / ".join(s["ids"]))
        for i, step in enumerate(s["steps"], 1):
            st.write(f"{i}. {step}")
    with st.expander("Протокол Z3"):
        st.json(data["formal_checks"])
elif page == "Уточнения":
    st.title(page)
    for d in data["defects"]:
        with st.expander(d["id"] + " · " + d["question"]):
            st.write(d["reason"])
            options = d.get("options", [])
            if options:
                st.radio(
                    "Варианты и последствия",
                    options,
                    index=None,
                    key=f"{selected}:{d['id']}:option",
                )
            journal = (entry if entry.is_dir() else archive) / (
                selected.stem + "-" + d["id"] + ".decision.txt"
            )
            note = st.text_area(
                "Решение владельца требования",
                value=journal.read_text() if journal.exists() else "",
                key=f"{selected}:{d['id']}:note",
            )
            if st.button("Сохранить решение", key=f"{selected}:{d['id']}:save"):
                picked = st.session_state.get(f"{selected}:{d['id']}:option")
                if note.strip() or picked:
                    journal.write_text(note.strip() or picked)
                    st.success("Решение записано для этого прогона.")
                else:
                    st.info("Выберите вариант или введите решение.")
    with st.expander("Вопросы из индивидуальной проверки"):
        for i in data["individual"]:
            if i["status"] == "question":
                st.write(i["id"] + " · " + i["criterion"] + " · " + i["reason"])
    st.subheader("Повторная проверка")
    st.caption(
        "Внесите согласованное решение в копию исходного документа и загрузите новую редакцию. Каждый прогон хранится отдельно."
    )
    revised = st.file_uploader("Новая редакция", type=["md", "pdf", "txt", "docx"])
    local = st.checkbox("Только локальная проверка")
    if st.button("Проверить новую редакцию", disabled=revised is None):
        perform(revised, local, data)
    comparison = st.session_state.get("comparison")
    if comparison and comparison[0] == choice:
        old = comparison[1]
        st.write(old["readiness"] + " → " + data["summary"]["readiness"])
        st.metric(
            "Замечания в новой версии",
            len(data["defects"]),
            delta=len(data["defects"]) - old["total_defects"],
            delta_color="inverse",
        )

else:
    st.title("Отчёт о проверке")
    visual = visual_report(data)
    st.download_button("Скачать визуальный отчёт", visual, selected.with_suffix(".html").name, "text/html")
    a, b = st.columns(2)
    a.download_button(
        "Скачать Markdown", report(data), selected.with_suffix(".md").name
    )
    b.download_button("Скачать JSON", selected.read_bytes(), selected.name)
    st.iframe(visual, height=800, alt="Визуальный отчёт аудита")
