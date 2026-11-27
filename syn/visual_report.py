"""Portable, script-free visual report built from a saved audit."""
from collections import Counter, defaultdict
from html import escape
from pathlib import Path

from .reporting import SEVERITY, STATUS

COLORS = {status: f'var(--{status})' for status in STATUS}
GUIDE = {
    'однозначность': 'Можно ли понять требование только одним способом?',
    'полнота': 'Описаны ли необходимые условия, действия и результаты?',
    'проверяемость': 'Можно ли объективно проверить результат?',
    'атомарность': 'Содержит ли пункт одно самостоятельное требование?',
    'необходимость': 'Понятно ли, для какой цели нужно это требование?',
    'реализуемость': 'Можно ли выполнить требование в заданных условиях?',
    'независимость от реализации': 'Отделён ли ожидаемый результат от способа реализации?',
    'согласованность': 'Совместимо ли требование с другими правилами документа?',
    'корректность': 'Верно ли описано ожидаемое поведение?',
    'прослеживаемость': 'Можно ли связать требование с его источником?',
}
READINESS = {'INCOMPLETE':'Проверка частичная', 'READY':'Документ готов', 'NOT READY':'Документ требует исправлений', 'REVIEW REQUIRED':'Требуется разбор замечаний'}


def h(value):
    return escape(str(value or ''))


def criteria_view(rows, requirements):
    groups = defaultdict(list)
    visible_criteria = {
        row['criterion'] for row in rows
        if row.get('status') in {'pass', 'question', 'defect', 'na'}
    }
    for row in rows:
        if row['criterion'] in visible_criteria:
            groups[row['criterion']].append(row)
    parts = []
    for number, (criterion, cells) in enumerate(groups.items(), 1):
        counts = Counter(x['status'] for x in cells)
        segments, legend, checks = [], [], []
        for status in ('pass', 'question', 'defect', 'unsupported', 'na'):
            count = counts.get(status, 0)
            if not count:
                continue
            tone = COLORS.get(status, 'gray')
            segments.append(f'<i style="--tone:{tone};flex-grow:{count}"></i>')
            legend.append(f'<span><i class="dot" style="--tone:{tone}"></i>{h(STATUS.get(status,status))} · {count}</span>')
        for x in cells:
            if x['status'] in {'unsupported', 'na'}:
                continue
            req = requirements.get(x['id'], {})
            label = STATUS.get(x['status'], x['status'])
            quote = x.get('evidence_quote') or req.get('quote')
            source_id = req.get('original_id')
            id_label = f'Код в документе: {source_id} · ID SYN.AI: {x["id"]}' if source_id and source_id != x['id'] else f'ID требования: {x["id"]}'
            checks.append(f'<article class="check" style="--tone:{COLORS.get(x["status"],"gray")}"><div class="line"><b>{h(id_label)}</b><span class="tag">{h(label)}</span></div><p>{h(x.get("reason"))}</p><small>{h(req.get("location"))}</small><blockquote>{h(quote)}</blockquote></article>')
        unassessed = counts.get('unsupported', 0) + counts.get('na', 0)
        parts.append(f'<details class="criterion"><summary><span class="criterion-name"><span class="criterion-number">{number:02}</span><span>{h(criterion.capitalize())}<small>{h(GUIDE.get(criterion.lower()))}</small></span></span><span class="criterion-total">{len(cells)} пунктов</span><div class="bar" role="img" aria-label="{h(criterion)}: {h(", ".join(f"{STATUS.get(k,k)} {v}" for k,v in counts.items()))}">{"".join(segments)}</div><div class="legend">{"".join(legend)}</div></summary><div class="criterion-body">{"".join(checks)}</div></details>')
    return '<div class="criteria-grid">'+''.join(parts)+'</div>' if parts else '<p>Оценки по критериям отсутствуют.</p>'


def findings_view(defects):
    cards = []
    for d in defects:
        status = 'Подтверждено' if d.get('status') == 'verified_defect' else 'Требует проверки'
        refs = ' · '.join(map(str,d.get('ids',[])))
        quotes = ''.join(f'<blockquote>{h(e.get("quote"))}<br><small>{h(e.get("id"))} · {h(e.get("location"))}</small></blockquote>' for e in d.get('evidence',[]))
        cards.append(f'<article class="proof"><div class="line"><div class="flow"><b>{h(refs)}</b><span aria-label="связано с">→</span><b>{h(d.get("id"))}</b></div><small>{status} · риск {h(SEVERITY.get(d.get("severity"),d.get("severity")))}</small></div><strong>{h(d.get("reason"))}</strong>{quotes}<p>{h(d.get("question"))}</p></article>')
    return ''.join(cards) or '<p>Агент не зарегистрировал замечаний в этом прогоне.</p>'


def visual_report(result):
    reqs = {x['id']: x for x in result.get('requirements', [])}
    cells = result.get('quality_matrix', result.get('individual', []))
    defects = result.get('defects', [])
    proofs = result.get('formal_proofs', result.get('formal_checks', []))
    assessed = sum(row.get('status') in {'pass','question','defect'} for row in cells)
    unassessed = sum(row.get('status') == 'unsupported' for row in cells)
    confirmed = sum(x.get('status') == 'verified_defect' for x in defects)
    priority = sum(x.get('severity') in {'critical','high'} for x in defects)
    all_criterion_count = len({x['criterion'] for x in cells})
    criterion_count = len({x['criterion'] for x in cells if x.get('status') in {'pass','question','defect'}})
    summary = result.get('summary', {})
    title = h(Path(result.get('document') or 'Отчёт аудита').name)
    css = Path(__file__).with_suffix('.css').read_text(encoding='utf-8')
    readiness = READINESS.get(summary.get('readiness'), 'Результат проверки')
    logic = []
    for p in proofs:
        state = p.get('result','')
        verdict = {'SAT':'Условия совместимы', 'UNSAT':'Условия противоречат друг другу'}.get(state,'Результат неопределён')
        rules = ' · '.join(map(str,p.get('constraints',[])))
        ids = ' · '.join(map(str,p.get('ids',[])))
        logic.append(f'<article class="proof"><div class="flow"><b>{h(ids)}</b> → <b>{h(state)}</b></div><strong>{verdict}</strong><p>{h(rules)}</p></article>')
    formal = ''.join(logic) or '<p>В этом прогоне нет формальных проверок.</p>'
    return f"""<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title} · SYN.AI</title><style>{css}</style></head><body><aside class="sidebar"><a class="logo" href="#top"><span>✓</span>SYN.AI</a><p class="side-label">РАБОЧЕЕ ПРОСТРАНСТВО</p><a class="side-item selected" href="#top">◷ &nbsp; Обзор</a><a class="side-item" href="#coverage">▤ &nbsp; Критерии</a><a class="side-item" href="#findings">＋ &nbsp; Замечания</a><div class="side-foot">SYN.AI · Аудит требований</div></aside><main id="top" class="report-main">
<div class="crumb">Рабочее пространство <span>›</span> <b>Результат проверки</b></div>
<div class="report-title"><div><span class="eyebrow">ОТЧЁТ ПРОВЕРКИ ТЗ</span><h1>{title}</h1><p>Результаты связаны с критериями и исходными пунктами документа.</p></div><span class="readiness">{h(readiness)}</span></div>
<div class="kpis"><article class="kpi"><span class="kpi-icon green">≡</span><small>ПУНКТЫ В ТЗ</small><strong>{len(reqs)}</strong><span>требований в реестре</span></article><article class="kpi"><span class="kpi-icon amber">◷</span><small>ОЦЕНКИ ПО КРИТЕРИЯМ</small><strong>{assessed} <i>/ {len(cells)}</i></strong><span>{criterion_count} из {all_criterion_count} критериев с результатом</span></article><article class="kpi"><span class="kpi-icon coral">!</span><small>ЗАМЕЧАНИЯ</small><strong>{len(defects)}</strong><span>{priority} высокого приоритета · {confirmed} подтверждено</span></article></div>
<section class="journey"><span class="eyebrow">КАК ЧИТАТЬ РЕЗУЛЬТАТ</span><h2>Путь от текста к решению</h2><p>Каждый этап объясняет следующий. Откройте замечание, чтобы увидеть связанные пункты и доказательства.</p><div class="journey-flow"><article><span>01</span><small>СОБРАТЬ</small><b>{len(reqs)} пунктов ТЗ</b><span>каждому присвоен ID</span></article><i>→</i><article><span>02</span><small>ОЦЕНИТЬ</small><b>{criterion_count} критериев</b><span>по каждому пункту</span></article><i>→</i><article><span>03</span><small>ОБЪЯСНИТЬ</small><b>{len(defects)} замечаний</b><span>с источником и причиной</span></article></div></section>
<section id="coverage" class="card"><div class="section-head"><div><span class="eyebrow">01 / ОХВАТ ПРОВЕРКИ</span><h2>Что именно проверяется?</h2><p>Здесь показаны только критерии, по которым агент получил результат. Критерии без оценок скрыты, поэтому пустые столбцы не мешают разбору. В карточках указаны исходный код пункта, внутренний ID SYN.AI и цитата из документа.</p></div><span class="tag">{assessed} из {len(cells)} оценок проверены · {criterion_count} из {all_criterion_count} критериев</span></div>{f'<p style="padding:12px 16px;border-radius:10px;background:#fff6e5;color:#805710">Проверка частичная: {unassessed} ячеек без надёжного вывода. Это не подтверждение соответствия — такие места требуют ручной проверки.</p>' if unassessed else ''}{criteria_view(cells,reqs)}</section>
<section id="findings" class="card"><div class="section-head"><div><span class="eyebrow">02 / РАЗБОР ЗАМЕЧАНИЙ</span><h2>От пункта к решению</h2><p>Связи ведут от требования к выводу агента и его доказательству.</p></div></div>{findings_view(defects)}</section>
<section id="logic" class="card"><div class="section-head"><div><span class="eyebrow">03 / ФОРМАЛЬНАЯ ПРОВЕРКА</span><h2>Совместимость условий</h2><p>Z3 проверяет, можно ли одновременно выполнить ограничения.</p></div></div>{formal}</section>
<footer class="report-footer">SYN.AI · Модель {h(result.get('metadata',{}).get('model'))} · SHA-256 {h(result.get('sha256'))}</footer>
</main></body></html>"""
