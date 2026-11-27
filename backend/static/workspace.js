let client, session, mode, page = 'landing', active = null;
let records = [], detail, historyError = '', hasMore = false, animation = 0, generation = 0;
let profileSummary = null, profileLoading = false, profileError = '';
let auditProgress = null;
let visualReportHtml = '', visualReportAuditId = null, visualReportLoading = false, visualReportError = '';
let assistantMessages = [], assistantLoading = false, assistantOpen = false;
let reviewData = null, reviewPdf = null, reviewPageNumber = 1, reviewScale = 1.15;
let selectedReviewItem = 0, selectedReviewEvidence = 0, selectedReviewRequirementId = null, reviewLoading = false, reviewError = '';
let reviewSuggestions = {}, reviewAccepted = [], reviewDraftContent = null, reviewDraftFilename = '', reviewGenerating = '', reviewRejected = {}, reviewEditing = {};
const profile = () => ({name: session?.user?.user_metadata?.full_name || session?.user?.email || 'Пользователь'});
const audits = () => records;
let revisionDraft = null, revisionLoading = false;
const enter = () => go(session ? 'dashboard' : 'signup');
function demo(){go('landing'); document.querySelector('#demoInner')?.scrollIntoView();}
function go(next){
  if (!session && !['landing','login','signup'].includes(next)) next = 'login';
  if (session && ['login','signup'].includes(next)) next = 'dashboard';
  generation++; page = next; render(); window.scrollTo(0,0);
  if (['dashboard','history'].includes(page)) loadHistory();
  if (page==='settings') loadProfile();
}
function message(text){
  const box = $('#toast'); box.textContent = text; box.classList.remove('hidden');
  clearTimeout(message.timer); message.timer = setTimeout(()=>box.classList.add('hidden'),6500);
}
async function api(path, options={}, asText=false){
  const {data,error} = await client.auth.getSession();
  if (error || !data.session) throw Error('Войдите в кабинет снова');
  const res = await fetch('/api/'+path,{...options,headers:{...options.headers,Authorization:'Bearer '+data.session.access_token}});
  if (!res.ok){
    const problem = await res.json().catch(()=>({}));
    throw Error(typeof problem.detail === 'string' ? problem.detail : 'Ошибка запроса '+res.status);
  }
  return res.status===204 ? null : asText ? res.text() : res.json();
}
function auth(){
  const signup = page === 'signup';
  return header() + `<main class="auth"><div class="auth-art"><div class="kicker">Ваш личный кабинет</div><h1>Ясность начинается<br>с <span class="good">вас.</span></h1><p>Документы, решения и история аудитов в одном пространстве.</p>${networkArt()}</div><section class="panel auth-card"><h2>${signup?'Создать профиль':'С возвращением'}</h2><form onsubmit="authenticate(event)"><div class="field"><label for="email">Электронная почта</label><input id="email" name="email" type="email" autocomplete="email" required></div><div class="field"><label for="password">Пароль</label><input id="password" type="password" name="password" autocomplete="${signup?'new-password':'current-password'}" required></div><button class="btn primary">${signup?'Зарегистрироваться':'Войти'}</button></form>${btn(signup?'Уже есть аккаунт':'Создать профиль', signup?"go('login')":"go('signup')",'ghost')}</section></main>`;
}
async function authenticate(event){
  event.preventDefault(); const form=event.target, button=form.querySelector('button');
  button.disabled=true;
  try {
    const credentials=Object.fromEntries(new FormData(form));
    const response=page==='signup' ? await client.auth.signUp({...credentials,options:{emailRedirectTo:location.origin}}) : await client.auth.signInWithPassword(credentials);
    if(response.error) throw response.error;
    if(!response.data.session) message('Проверьте почту и подтвердите регистрацию.');
  } catch(e){message(e.message)} finally{button.disabled=false}
}
async function logout(){const {error}=await client.auth.signOut({scope:'local'}); if(error) message(error.message);}
async function loadProfile(){
  profileLoading=true;profileError='';render();
  try{profileSummary=await api('profile');}
  catch(e){profileError=e.message;}
  finally{profileLoading=false;if(page==='settings')render();}
}
async function saveProfile(event){
  event.preventDefault();const form=event.currentTarget,button=form.querySelector('button');
  const fullName=String(new FormData(form).get('full_name')||'').trim();
  if(!fullName){message('Введите имя для профиля.');return;}
  button.disabled=true;
  try{
    const {data,error}=await client.auth.updateUser({data:{full_name:fullName}});
    if(error)throw error;
    session={...session,user:data.user};
    if(profileSummary)profileSummary={...profileSummary,full_name:fullName};
    message('Имя профиля сохранено.');render();
  }catch(e){message(e.message||'Не удалось сохранить профиль.');}
  finally{button.disabled=false;}
}
async function deleteAudit(event,id){
  event.preventDefault();event.stopPropagation();
  const audit=records.find(row=>row.id===id);
  if(!audit)return;
  const title=audit.name||'этот отчёт';
  if(!window.confirm(`Удалить «${title}» вместе с отчётом, исходной версией документа и ответами? Это действие нельзя отменить.`))return;
  const button=event.currentTarget;button.disabled=true;
  try{
    await api(`audits/${id}`,{method:'DELETE'});
    records=records.filter(row=>row.id!==id);
    if(detail?.id===id){detail=null;active=null;page='history';}
    if(profileSummary)profileSummary=await api('profile').catch(()=>profileSummary);
    message('Отчёт удалён.');render();
  }catch(e){button.disabled=false;message(e.message||'Не удалось удалить отчёт.');}
}
async function loadHistory(more=false){
  const stamp=generation;
  try {
    const data=await api('audits?offset='+(more?records.length:0));
    if(stamp!==generation) return;
    const rows=data.map(a=>({...a,name:a.version.name}));
    records=more?records.concat(rows):rows; hasMore=data.length===50; historyError='';
  } catch(e){if(stamp!==generation)return;historyError=e.message;}
  render();
}
function historyView(){
  return `<link rel="stylesheet" href="/static/account.css">`+heading('Кабинет',page==='history'?'История аудитов':'Мои аудиты',esc(profile().name),btn('Новый аудит',"go('new')",'primary','plus'))+
    (historyError?`<div class="notice">${esc(historyError)} ${btn('Повторить','loadHistory()','ghost')}</div>`:'')+
    (records.length?'<div class="historycards">'+records.map(a=>`<article class="history-entry"><button class="historycard" onclick="openAudit('${a.id}')"><span class="iconfile" aria-hidden="true">▤</span><h3>${esc(a.name)}</h3><p>v${esc(a.version.version)} · ${esc(new Date(a.created_at).toLocaleString('ru-RU'))}</p><span class="chip ${a.status==='completed'?'':'warn'}">${esc(a.status==='completed'?'Проверка завершена':a.status||'Статус неизвестен')}</span></button><button class="btn ghost danger history-delete" aria-label="Удалить отчёт ${esc(a.name)}" title="Удалить отчёт" onclick="deleteAudit(event,'${a.id}')">Удалить</button></article>`).join('')+'</div>':historyError?'':'<div class="empty"><p>Здесь появятся результаты ваших аудитов.</p></div>')+
    (hasMore?btn('Показать ещё','loadHistory(true)','ghost'):'');
}
function settingsView(){
  const summary=profileSummary||{};
  const joined=summary.created_at?new Date(summary.created_at).toLocaleDateString('ru-RU',{year:'numeric',month:'long',day:'numeric'}):'—';
  return `<link rel="stylesheet" href="/static/account.css">${heading('Профиль','Личный кабинет','Управляйте профилем и быстро переходите к своим документам.',btn('История аудитов',"go('history')",'ghost'))}${profileError?`<div class="notice">${esc(profileError)} <button class="btn ghost" onclick="loadProfile()">Повторить</button></div>`:''}<div class="account-overview"><section class="profile-visual"><div><div class="avatar">${esc(profile().name.slice(0,1).toUpperCase())}</div><h2>${esc(profile().name)}</h2><p>${esc(summary.email||session?.user?.email||'')}</p></div><span class="chip">Профиль SYN.AI</span></section><section class="account-stats"><article class="panel"><span class="metric-label">Проверенные документы</span><strong class="metric">${profileLoading?'…':esc(summary.document_count??'—')}</strong><p>Документы в вашей истории</p></article><article class="panel"><span class="metric-label">Отчёты</span><strong class="metric">${profileLoading?'…':esc(summary.audit_count??'—')}</strong><p>Сохранённые результаты проверок</p></article><article class="panel"><span class="metric-label">С нами с</span><strong class="account-date">${esc(joined)}</strong><p>Дата создания аккаунта</p></article></section></div><div class="settings-grid"><section class="panel"><div class="tab-intro"><h2>Данные профиля</h2><p>Имя видно в вашем рабочем кабинете. Почта используется для входа.</p></div><form onsubmit="saveProfile(event)"><div class="field"><label for="profile-name">Имя</label><input id="profile-name" name="full_name" autocomplete="name" maxlength="100" value="${esc(summary.full_name||session?.user?.user_metadata?.full_name||'')}" placeholder="Как к вам обращаться"></div><div class="field"><label for="profile-email">Электронная почта</label><input id="profile-email" type="email" value="${esc(summary.email||session?.user?.email||'')}" readonly aria-describedby="email-help"><small id="email-help" class="muted">Почту можно изменить в настройках аккаунта.</small></div><button class="btn primary" ${profileLoading?'disabled':''}>Сохранить имя</button></form></section><section class="panel account-actions"><div class="tab-intro"><h2>Работа с документами</h2><p>Все ваши проверки доступны в одном месте.</p></div><a class="account-link" href="#" onclick="event.preventDefault();go('history')"><span>▤</span><div><strong>История аудитов</strong><small>Открыть, скачать или удалить отчёт</small></div><b>→</b></a><a class="account-link" href="#" onclick="event.preventDefault();go('new')"><span>＋</span><div><strong>Новый аудит</strong><small>Загрузить документ и начать проверку</small></div><b>→</b></a><div class="account-privacy"><strong>Ваши документы</strong><p>Отчёты доступны только в вашем аккаунте. Удаление отчёта также удаляет его связанную исходную версию.</p></div></section></div>`;
}
function upload(){
  if(auditProgress){
    const stages=['Разбор файла','Извлечение требований','Проверка 10 критериев','Поиск конфликтов','Сбор отчёта'];
    if(auditProgress.status==='failed') return heading('Аудит','Не удалось завершить проверку',esc(auditProgress.error||'Попробуйте ещё раз.'))+`<article class="panel audit-progress"><h2>Проверка остановлена</h2><p>${esc(auditProgress.error||'Попробуйте ещё раз.')}</p><button class="btn primary" onclick="auditProgress=null;render()">Загрузить документ снова</button></article>`;
    const pct=Math.max(0,Math.min(100,Number(auditProgress.progress)||0));
    return heading('Аудит документа','Проверка в работе','Этапы обновляются по мере выполнения задач агентом.')+
      `<section class="panel audit-progress" aria-live="polite"><div class="progress-heading"><div><span class="kicker">${auditProgress.status==='queued'?'В ОЧЕРЕДИ':'АНАЛИЗ ДОКУМЕНТА'}</span><h2>${esc(auditProgress.stage||'Подготовка проверки')}</h2></div><strong class="progress-number">${pct}%</strong></div><div class="progress-track" role="progressbar" aria-valuenow="${pct}" aria-valuemin="0" aria-valuemax="100"><i style="width:${pct}%"></i></div><div class="progress-stages">${stages.map((name,index)=>{const edge=[12,35,74,91,99][index];const done=pct>=edge;const current=!done&&pct>=[0,12,35,74,91][index];return `<div class="progress-stage ${done?'done':''} ${current?'current':''}"><span>${done?'✓':String(index+1).padStart(2,'0')}</span><div><strong>${name}</strong><small>${done?'Готово':current?'Сейчас выполняется':'Следующий этап'}</small></div></div>`}).join('')}</div><p class="progress-note">Процент показывает выполненные этапы анализа. Скорость зависит от объёма ТЗ и ответа модели.</p></section>`;
  }
  return heading('Документы','Новый аудит','Загрузите ТЗ или запустите проверку на transfers-v1.1.md.')+
    `<form class="panel formmax" onsubmit="submitAudit(event)"><div class="field"><label for="source">Техническое задание · до 5 МиБ</label><input id="source" type="file" accept=".md,.txt,.pdf,.docx"></div><div class="field"><label for="doc">Версия документа</label><select id="doc"><option value="">Новый документ</option>${[...new Map(records.map(a=>[a.version.document_id,a])).values()].map(a=>`<option value="${a.version.document_id}">Новая версия · ${esc(a.name)}</option>`).join('')}</select></div><p>Режим анализа · ${mode==='rules'?'локальные правила и Z3':'модель и Z3'}</p><div class="actions"><button class="btn primary" value="upload">Проверить файл</button><button class="btn ghost" value="example">Проверить ТЗ 1.1</button></div><p role="status" id="progress"></p></form>`;
}
async function submitAudit(event){
  event.preventDefault(); const stamp=generation, form=event.target, data=new FormData();
  if(event.submitter.value==='example') data.append('example','true');
  else {const f=$('#source').files[0]; if(!f || f.size>16777216){message('Выберите файл до 16 МиБ');return} data.append('file',f);}
  if($('#doc').value) data.append('document_id',$('#doc').value);
  auditProgress={status:'uploading',progress:1,stage:'Загрузка файла'};render();
  try{
    const {data:authData,error:authError}=await client.auth.getSession();
    if(authError||!authData.session)throw Error('Войдите в кабинет снова');
    const job=await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();xhr.open('POST','/api/audits/jobs');
      xhr.setRequestHeader('Authorization','Bearer '+authData.session.access_token);
      xhr.upload.onprogress=e=>{if(e.lengthComputable){auditProgress={status:'uploading',progress:Math.max(1,Math.round(e.loaded/e.total*5)),stage:'Загрузка файла'};render()}};
      xhr.onload=()=>{let payload={};try{payload=JSON.parse(xhr.responseText)}catch{};if(xhr.status>=200&&xhr.status<300)resolve(payload);else reject(Error(payload.detail||'Не удалось запустить аудит'))};
      xhr.onerror=()=>reject(Error('Проблема с соединением при загрузке файла'));
      xhr.send(data);
    });
    auditProgress={status:'queued',progress:5,stage:'В очереди на проверку'};render();
    while(stamp===generation){
      const jobState=await api('audits/jobs/'+job.job_id);
      auditProgress=jobState;render();
      if(jobState.status==='failed')return;
      if(jobState.status==='completed'){
        auditProgress=null;
        await openAudit(jobState.audit_id);
        await loadHistory();
        return;
      }
      await new Promise(resolve=>setTimeout(resolve,600));
    }
  }catch(e){auditProgress={status:'failed',progress:100,stage:'Не удалось завершить аудит',error:e.message};render()}
}
async function openAudit(id){
  const stamp=++generation;
  try{const row=await api('audits/'+id); if(stamp!==generation)return;
    detail=row;active=id;page='audit';revisionDraft=null;
    visualReportHtml='';visualReportAuditId=id;visualReportLoading=false;visualReportError='';
    assistantMessages=[];assistantLoading=false;assistantOpen=false;
    render();loadEmbeddedReport(id);
    if(/\.pdf$/i.test(detail.version.name))openDocumentReview();
  }catch(e){if(stamp===generation)message(e.message)}
}
async function loadEmbeddedReport(id){
  if(visualReportLoading||visualReportHtml&&visualReportAuditId===id)return;
  visualReportLoading=true;visualReportAuditId=id;visualReportError='';render();
  try{
    const html=await api(`audits/${id}/report.html`,{},true);
    if(detail?.id!==id)return;
    visualReportHtml=html;
  }catch(e){if(detail?.id===id)visualReportError=e.message}
  finally{if(detail?.id===id){visualReportLoading=false;render()}}
}
const panel=(title,body)=>`<article class="panel"><h3>${esc(title)}</h3>${body}</article>`;
const table=(headers,rows)=>rows.length?`<div class="tablewrap"><table><thead><tr>${headers.map(v=>'<th>'+esc(v)+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`:'<p>Записей в этом аудите нет.</p>';
const SCORED_STATUSES=new Set(['pass','question','defect','na']);
const PRIORITY_RANK={critical:4,high:3,medium:2,low:1};
function priorityName(severity){return ({critical:'Критический',high:'Высокий',medium:'Средний',low:'Низкий'})[String(severity||'').toLowerCase()]||'Приоритет не определён'}
function priorityAction(severity){const rank=PRIORITY_RANK[String(severity||'').toLowerCase()]||0;return rank>=3?'Решить до начала разработки':rank===2?'Разобрать до согласования требований':rank===1?'Можно решить после более срочных замечаний':'Нужно определить приоритет с командой'}
function assessedCriterionNames(cells=[]){return [...new Set(cells.filter(cell=>SCORED_STATUSES.has(cell.status)).map(cell=>cell.criterion))]}
function requirementsView(r){
  const matrix=r.quality_matrix||r.individual||[];
  const rows=(r.requirements||[]).map((req,index)=>{
    const linked=(r.defects||[]).filter(item=>(item.ids||[]).includes(req.id));
    const clarification=(r.clarifications||[]).find(item=>(item.ids||[]).includes(req.id));
    const cells=matrix.filter(item=>item.id===req.id);
    const hasScored=cells.some(item=>SCORED_STATUSES.has(item.status));
    const severity=linked.map(item=>String(item.severity||'').toLowerCase()).sort((a,b)=>(PRIORITY_RANK[b]||0)-(PRIORITY_RANK[a]||0))[0];
    const state=linked.length?'Есть замечание':clarification?'Нужно решение команды':cells.some(item=>item.status==='unsupported')?(hasScored?'Часть критериев без вывода':'Нет надёжных оценок'):'Замечаний в оценённых критериях нет';
    const displayText=qmRequirementText(req);
    const rank=PRIORITY_RANK[severity]||(clarification?2:0);
    const criteria=cells.filter(item=>SCORED_STATUSES.has(item.status));
    const problemDetails=linked.map(item=>`<article class="requirement-priority"><strong>${esc(priorityName(item.severity))} · ${esc(item.id)}</strong><p>${esc(item.reason||item.question||'Нужно проверить это замечание.')}</p><small>${esc(priorityAction(item.severity))}.</small></article>`).join('');
    const clarificationDetail=clarification?`<article class="requirement-priority"><strong>Открытый вопрос · нужно решение владельца требования</strong><p>${esc(clarification.question)}</p><small>Ответьте в разделе «Решения команды».</small></article>`:'';
    const chips=criteria.map(item=>`<span class="chip ${item.status==='defect'||item.status==='question'?'warn':''}">${esc(qmCriterion(item.criterion))} · ${esc(QM_STATUS[item.status]?.[1]||item.status)}</span>`).join('');
    const priorityTag=severity?`${priorityName(severity)} приоритет`:clarification?'Открытый вопрос':hasScored?'Проверено':'Не проверено полностью';
    return {rank,index,html:`<details class="requirement-card"><summary><span><small class="muted">${esc(qmRequirementIds(req))}</small><strong>${esc(displayText)}</strong></span><span class="tag ${rank>=3||clarification?'warn':''}">${priorityTag} · ${state}</span></summary><div class="requirement-card-body"><h4>Формулировка из документа</h4><blockquote>${esc(req.quote||displayText)}</blockquote><p class="muted small">Место в файле: ${esc(req.location||'не определено')}</p>${problemDetails}${clarificationDetail}${chips?`<h4>Результаты по критериям</h4><div class="criterion-chips">${chips}</div>`:'<p class="muted">Для этого пункта нет оценок с надёжным выводом.</p>'}</div></details>`};
  }).sort((a,b)=>b.rank-a.rank||a.index-b.index).map(row=>row.html).join('');
  const unresolved=(matrix.filter(item=>item.status==='unsupported').length);
  return `<div class="requirement-priority-guide"><strong>Как читать этот список</strong><p>Сначала идут критические и высокие замечания, затем средние и низкие. В каждой карточке есть исходный текст, приоритет, причина и оценки.</p><p><b>Код в документе</b> — метка автора, например L-01. <b>ID в SYN.AI</b> — внутренний номер, например R002. ${unresolved?`${unresolved} оценок без надёжного вывода отмечены отдельно и не считаются соответствием.`:''}</p></div><div class="requirements-list">${rows||'<p>Требования не найдены.</p>'}</div>`;
}

function qmRequirementText(req={}){
    const summary=String(req.summary||'').trim();
    const isCode=value=>/^(?:[A-ZА-Я]{1,8}[-–]\d+\.?|R\d{3,})$/i.test(value);
    if(summary&&!isCode(summary)&&summary!==req.original_id&&summary!==req.id)return summary;
    return String(req.quote||'').trim()||'Текст требования не извлечён — проверьте исходный документ.';
}

function qmRequirementIds(req={}){
    return req.original_id&&req.original_id!==req.id
        ? `Код в документе: ${req.original_id} · ID в SYN.AI: ${req.id}`
        : `ID требования: ${req.id||req.original_id||'не присвоен'}`;
}

const QM_STATUS = {
    pass: ['✓', 'Соответствует', '#e8f4e8', '#2f7d4b'],
    defect: ['!', 'Замечание', '#fff0ed', '#b94d42'],
    question: ['?', 'Уточнить', '#fff6e5', '#9a6b16'],
    unsupported: ['·', 'Без вывода', '#f1f4f1', '#87948a'],
    na: ['·', 'Не применимо', '#f1f4f1', '#87948a']
};

let qmCells = [];
let qmRequirements = [];

function qmCriterion(value) {
    const names = {
        unambiguity: 'Однозначность',
        clarity: 'Ясность',
        completeness: 'Полнота',
        consistency: 'Согласованность',
        verifiability: 'Проверяемость',
        feasibility: 'Реализуемость',
        necessity: 'Необходимость',
        singularity: 'Атомарность',
        atomicity: 'Атомарность',
        correctness: 'Корректность',
        traceability: 'Прослеживаемость',
        implementation_independence:
            'Независимость реализации'
    };
    const key = String(value).toLowerCase()
        .replace(/[\s-]+/g, '_');
    return names[key] || value;
}

function qmFilter() {
    const query = document
        .getElementById('qm-search')
        .value.toLowerCase();
    const status = document
        .getElementById('qm-status').value;

    document.querySelectorAll('.qm-row')
        .forEach(row => {
            const matchesText =
                row.dataset.search.includes(query);
            const matchesStatus =
                !status ||
                row.dataset.status.split(',').includes(status);
            row.hidden = !(matchesText && matchesStatus);
        });
}

function qmSelect(index) {
    const cell = qmCells[index];
    if (!cell) return;

    const req = qmRequirements.find(
        x => x.id === cell.id
    ) || {};

    const status = QM_STATUS[cell.status]
        || QM_STATUS.unsupported;

    const links = Array.isArray(cell.defect_ids)
        ? cell.defect_ids : [];

    document.getElementById('qm-detail').innerHTML = `
        <div style="color:#91a397;font-size:12px">
            ДЕТАЛИ ПРОВЕРКИ
        </div>
        <h3>${esc(qmRequirementIds(req))}
            · ${esc(qmCriterion(cell.criterion))}
        </h3>
        <p>${esc(qmRequirementText(req))}</p>
        <p style="color:${status[3]}">${status[0]} ${status[1]}</p>
        <p>${esc(cell.reason || (cell.status==='unsupported'?'Надёжная оценка не получена; ячейка не считается проверенной.':cell.status==='na'?'Критерий не применяется к этому пункту.':''))}</p>
        <h4>Исходный текст</h4>
        <blockquote>
            ${esc(cell.evidence_quote || req.quote || '—')}
        </blockquote>
        <p style="color:#91a397">
            Источник: ${esc(req.location || cell.source_id || '—')}
        </p>
        <p>Связанные дефекты:
            ${esc(links.join(', ') || 'Нет')}
        </p>
    `;

    document.querySelectorAll('.qm-cell')
        .forEach(b => b.style.outline = 'none');

    const button = document.getElementById(
        'qm-cell-' + index
    );
    if (button) {
        button.style.outline = '2px solid #b3fb9c';
    }
}

function qualityMatrix(r) {
    qmRequirements = Array.isArray(r.requirements)
        ? r.requirements : [];

    qmCells = Array.isArray(r.quality_matrix)
        ? r.quality_matrix
        : Array.isArray(r.individual)
            ? r.individual : [];

    if (!qmCells.length) {
        return panel(
            'Матрица качества',
            '<p>В сохранённом аудите нет оценок.</p>'
        );
    }

    const allCriteria = [
        ...new Set(qmCells.map(c => c.criterion))
    ];
    const criteria = assessedCriterionNames(qmCells);
    const checkedCells=qmCells.filter(cell=>criteria.includes(cell.criterion));

    const lookup = new Map(
        qmCells.map((cell, index) => [
            JSON.stringify([cell.id, cell.criterion]),
            index
        ])
    );

    const counts = Object.fromEntries(
        Object.keys(QM_STATUS).map(k => [
            k, checkedCells.filter(c => c.status === k).length
        ])
    );
    const allUnassessedCount=qmCells.filter(c=>c.status==='unsupported').length;

    if(!criteria.length){
        const hiddenCount=allCriteria.length;
        return panel('Матрица качества',`<p>По этому документу пока нет критериев с надёжной оценкой. Чтобы не показывать пустые столбцы, матрица отображает только критерии с результатом.</p><p class="muted">Без вывода: ${allUnassessedCount} ячеек · критериев без оценок: ${hiddenCount}.</p>`);
    }

    const rows = qmRequirements.map(req => {
        const statuses = new Set();

        const cells = criteria.map(criterion => {
            const index = lookup.get(
                JSON.stringify([req.id, criterion])
            );
            if (index === undefined) {
                statuses.add('unsupported');
                return '<td class="qm-empty" title="Оценка не получена" aria-label="Без вывода: оценка не получена">·</td>';
            }

            const cell = qmCells[index];
            const key = QM_STATUS[cell.status]
                ? cell.status : 'unsupported';
            statuses.add(key);

            const st = QM_STATUS[key];
            if (key === 'unsupported' || key === 'na') {
                const description=key==='na'?'Критерий не применяется':'Вывод не получен';
                return `<td style="text-align:center;padding:7px"><button type="button" class="qm-cell qm-empty" id="qm-cell-${index}" onclick="qmSelect(${index})" title="${description}; нажмите для пояснения" aria-label="${description}; нажмите для пояснения">·</button></td>`;
            }

            return `
                <td style="text-align:center;padding:7px">
                    <button
                        type="button"
                        class="qm-cell"
                        id="qm-cell-${index}"
                        onclick="qmSelect(${index})"
                        title="${esc(st[1])}"
                        style="
                            width:38px;height:38px;
                            border-radius:8px;
                            border:1px solid ${st[3]}33;
                            background:${st[2]};
                            color:${st[3]};
                            cursor:pointer;
                            font-size:17px;
                            font-weight:600;
                        "
                    >${st[0]}</button>
                </td>`;
        }).join('');

        return `
            <tr class="qm-row"
                data-search="${esc(
                    [req.id, req.original_id, req.summary, qmRequirementText(req)]
                    .filter(Boolean).join(' ').toLowerCase()
                )}"
                data-status="${[...statuses].join(',')}">
                <td style="min-width:110px">
                    <small style="display:block;color:#718078;max-width:300px;line-height:1.45">${esc(qmRequirementIds(req))}</small>
                    <strong style="display:block;margin-top:5px;max-width:340px;white-space:normal">${esc(qmRequirementText(req))}</strong>
                </td>
                ${cells}
            </tr>`;
    }).join('');

    const legend = Object.entries(QM_STATUS)
        .map(([key, st]) => `
            <span style="
                display:inline-flex;
                align-items:center;
                gap:7px;
                margin:5px 15px 5px 0;
                color:${st[3]};
                font-size:13px;
            ">
                ${st[0]} ${st[1]} · ${counts[key]}
            </span>
        `).join('');

    const unassessed = counts.unsupported;

    return `
        <style>
            .qm-row[hidden] {
                display:none !important;
            }
            .qm-cell:hover {
                filter:brightness(1.35);
                transform:translateY(-2px);
            }
            .qm-cell {
                transition:all .18s ease;
            }
            .qm-empty {
                width:38px;height:38px;border-radius:8px;
                border:1px solid #dfe6df;background:#f1f4f1;
                color:#738078;cursor:pointer;font-size:18px;
            }
            .qm-scroll {
                overflow-x:auto;
                max-width:100%;
            }
            .qm-scroll th {
                min-width:95px;
                white-space:normal;
                font-size:11px;
                text-align:center;
            }
        </style>

        <div class="metrics">
            ${metric('Требования', qmRequirements.length)}
            ${metric('Критерии', criteria.length)}
            ${metric('Оценено', counts.pass + counts.question + counts.defect + counts.na)}
        </div>

        <article class="panel">
            <div style="
                color:#91a397;
                font-size:12px;
                letter-spacing:2px;
            ">МАТРИЦА ОЦЕНОК</div>

            <h2>Матрица качества требований</h2>
            <p>В строках показан текст требования. «Код в документе» — исходная метка, например L-01; «ID в SYN.AI» — внутренний номер, например R002. Нажмите на цветную ячейку, чтобы изучить вывод и источник.</p>

            <p class="muted">Показаны ${criteria.length} из ${allCriteria.length} критериев, по которым есть результат. ${allCriteria.length-criteria.length?`${allCriteria.length-criteria.length} критерия без оценки скрыты.`:''} Серые ячейки внутри таблицы — отдельные пункты без надёжного вывода; они не считаются соответствием.</p>

            <div style="margin:16px 0">
                ${legend}
            </div>

            <div style="
                display:flex;
                flex-wrap:wrap;
                gap:12px;
                margin:20px 0;
            ">
                <input id="qm-search"
                    type="search"
                    placeholder="Поиск требования..."
                    oninput="qmFilter()"
                    style="flex:1;min-width:180px">

                <select id="qm-status"
                    onchange="qmFilter()">
                    <option value="">Все статусы</option>
                    ${Object.entries(QM_STATUS)
                        .map(([key,st]) =>
                            `<option value="${key}">
                                ${st[1]}
                            </option>`
                        ).join('')}
                </select>
            </div>

            <div class="qm-scroll">
                <table>
                    <thead>
                        <tr>
                            <th>Коды и формулировка требования</th>
                            ${criteria.map(c =>
                                '<th>' + esc(qmCriterion(c))
                                + '</th>'
                            ).join('')}
                        </tr>
                    </thead>
                    <tbody>${rows}</tbody>
                </table>
            </div>
        </article>

        <article class="panel" id="qm-detail">
            <h3>Детали оценки</h3>
            <p>Выберите любую ячейку матрицы.</p>
        </article>
    `;
}


function auditOverview(r){
  const cells = r.quality_matrix || r.individual || [];
  const stats = Object.fromEntries(Object.keys(QM_STATUS).map(key => [
    key, cells.filter(cell => cell.status === key).length
  ]));
  const covered = stats.pass + stats.defect + stats.question + stats.na;
  const affected = new Set([...(r.defects||[]).flatMap(item=>item.ids), ...(r.clarifications||[]).flatMap(item=>item.ids)]);
  const checkedCriteria=assessedCriterionNames(cells);
  const allCriteria=[...new Set(cells.map(cell=>cell.criterion))];
  const criterionRows = checkedCriteria.map(name => {
    const rows = cells.filter(cell => cell.criterion === name);
    const count = status => rows.filter(cell => cell.status === status).length;
    const total = rows.length || 1;
    return `<div class="overview-criterion"><div class="spread"><strong>${esc(qmCriterion(name))}</strong><span class="muted small">${count('pass')} ok · ${count('defect')} замечаний · ${count('question')} уточнений</span></div><div class="overview-bar" role="img" aria-label="${esc(qmCriterion(name))}: ${count('pass')} соответствует, ${count('defect')} дефектов, ${count('question')} уточнений"><i class="ok" style="width:${count('pass')/total*100}%"></i><i class="issue" style="width:${count('defect')/total*100}%"></i><i class="ask" style="width:${count('question')/total*100}%"></i><i class="empty" style="width:${(count('unsupported')+count('na'))/total*100}%"></i></div></div>`;
  }).join('');
  const statusTitle = r.summary.readiness === 'READY' ? 'Можно переходить к разработке' : r.summary.readiness === 'INCOMPLETE' ? 'Нужно уточнить ТЗ перед разработкой' : 'Сначала разберите важные замечания';
  return `<section class="result-lead"><div class="kicker">ИТОГ АУДИТА</div><h2>${esc(statusTitle)}</h2><p>${r.defects.length ? `Найдено ${r.defects.length} замечаний. Начните с карточек высокого приоритета.` : 'Замечаний в выполненных проверках нет.'}</p><div class="overview-actions"><button class="btn primary" onclick="toggleAuditAssistant()"><span aria-hidden="true">✦</span> Спросить ИИ-ассистента</button><button class="btn ghost" onclick="document.getElementById('visual-report-section')?.scrollIntoView({behavior:'smooth'})">Открыть полный отчёт ↓</button></div></section>
    <section class="panel overview-quality"><div><div class="kicker">ОХВАТ ПРОВЕРКИ</div><h2>Качество требований</h2><p class="muted small">${cells.length ? `${covered} из ${cells.length} ячеек имеют результат` : 'Матрица оценок не сформирована'}${stats.unsupported ? ` · ${stats.unsupported} без вывода` : ''}</p><p class="muted small">Показаны только критерии с результатами: ${checkedCriteria.length} из ${allCriteria.length}.</p></div><div class="overview-chart">${criterionRows||'<p>Пока нет критериев с надёжной оценкой.</p>'}</div></section>`;
}

function toggleAuditAssistant(){assistantOpen=!assistantOpen;render();if(assistantOpen)setTimeout(()=>$('#assistant-question')?.focus(),30)}
function auditAssistantView(){
  const transcript=assistantMessages.map(item=>`<div class="assistant-message ${item.role==='user'?'user':'bot'}"><span>${item.role==='user'?'Вы':'SYN.AI'}</span><p>${esc(item.text)}</p></div>`).join('');
  return `<button class="assistant-fab ${assistantOpen?'is-open':''}" onclick="toggleAuditAssistant()" aria-label="Открыть ИИ-ассистента"><span>✦</span><span>ИИ-ассистент</span></button><aside class="assistant-drawer ${assistantOpen?'open':''}" aria-label="ИИ-ассистент"><header><div><span class="assistant-spark">✦</span><div><strong>ИИ-ассистент SYN.AI</strong><small>Ответы по результатам этого аудита</small></div></div><button class="assistant-close" aria-label="Закрыть ассистента" onclick="toggleAuditAssistant()">×</button></header><div id="assistant-transcript" class="assistant-transcript">${transcript||'<div class="assistant-welcome"><span>✦</span><strong>Разберём результат вместе</strong><p>Спросите, почему появилось замечание, где оно подтверждается или что проверить дальше.</p><div class="assistant-prompts"><button onclick="useAssistantPrompt(this)">Почему найден конфликт?</button><button onclick="useAssistantPrompt(this)">Что нужно уточнить?</button></div></div>'}${assistantLoading?'<div class="assistant-message bot"><span>SYN.AI</span><p class="assistant-typing">Изучаю результаты аудита…</p></div>':''}</div><form class="assistant-form" onsubmit="askAuditAssistant(event)"><textarea id="assistant-question" name="question" rows="2" maxlength="3000" placeholder="Задайте вопрос по этому аудиту…" required></textarea><button class="btn primary" ${assistantLoading?'disabled':''}>Отправить&nbsp; ↑</button></form><p class="assistant-caption">Ассистент отвечает по этому аудиту и может ошибаться — сверяйте цитаты с источником.</p></aside>${assistantOpen?'<button class="assistant-scrim" aria-label="Закрыть ассистента" onclick="toggleAuditAssistant()"></button>':''}`;
}
function useAssistantPrompt(button){const input=$('#assistant-question');if(input){input.value=button.textContent;input.focus()}}
async function askAuditAssistant(event){
  event.preventDefault();if(assistantLoading||!detail)return;
  const form=event.currentTarget,question=form.elements.question.value.trim();if(question.length<2)return;
  assistantMessages.push({role:'user',text:question});assistantLoading=true;render();
  try{const result=await api(`audits/${detail.id}/assistant`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({question})});assistantMessages.push({role:'assistant',text:result.answer})}
  catch(error){assistantMessages.push({role:'assistant',text:error.message})}
  finally{assistantLoading=false;render();const box=$('#assistant-transcript');if(box)box.scrollTop=box.scrollHeight;$('#assistant-question')?.focus()}
}

function embeddedReportView(){
  const body=visualReportLoading?'<div class="embedded-report-state"><span class="assistant-spinner"></span><strong>Собираем визуальный отчёт</strong><p>Загружаем статистику, критерии и доказательства этого аудита.</p></div>':visualReportError?`<div class="embedded-report-state"><strong>Не удалось загрузить отчёт</strong><p>${esc(visualReportError)}</p><button class="btn ghost" onclick="loadEmbeddedReport('${detail.id}')">Повторить</button></div>`:'<iframe id="visual-report-frame" class="visual-report-frame" title="Полный визуальный отчёт по аудиту" loading="lazy" sandbox="allow-same-origin"></iframe>';
  return `<section id="visual-report-section" class="audit-section embedded-report-section"><div class="embedded-report-heading"><div><span class="kicker">ПОЛНЫЙ РЕЗУЛЬТАТ АУДИТА</span><h2>Визуальный отчёт</h2><p>Все цифры, оценки критериев и замечания собраны из результата этого аудита.</p></div><button class="btn ghost" onclick="downloadReport('html')">Скачать HTML</button></div>${body}</section>`;
}
function hydrateEmbeddedReport(){
  const frame=$('#visual-report-frame');if(!frame||!visualReportHtml||frame.dataset.auditId===detail?.id)return;
  frame.dataset.auditId=detail.id;
  const overrides='<style>.sidebar{display:none!important}.report-main{margin:0!important;max-width:none!important;padding:24px!important}.crumb{margin-bottom:18px}.report-title{flex-wrap:wrap}.kpis{gap:12px}.journey{margin:18px 0}.card{margin:16px 0}@media(max-width:700px){.report-main{padding:14px!important}.report-title{align-items:flex-start}.readiness{white-space:normal}.kpis{grid-template-columns:1fr}.section-head{align-items:flex-start;flex-direction:column}}</style>';
  frame.onload=()=>{try{frame.style.height=Math.max(900,frame.contentDocument.documentElement.scrollHeight+20)+'px'}catch{frame.style.height='1800px'}};
  frame.srcdoc=visualReportHtml.replace('</head>',overrides+'</head>');
}

async function prepareRevision(){
  revisionLoading=true;render();
  try { revisionDraft=await api(`audits/${detail.id}/revision-draft`,{method:'POST'}); }
  catch(e){message(e.message)}
  finally{revisionLoading=false;render();}
}
async function submitRevision(event){
  event.preventDefault();
  const text=$('#revision-content').value;
  if(!text.trim()){message('Черновик пуст');return;}
  const filename=revisionDraft.filename||detail.version.name;
  const blob=new Blob([text],{type:filename.toLowerCase().endsWith('.txt')?'text/plain':'text/markdown'});
  const file=new File([blob],filename,{type:blob.type});
  const data=new FormData();data.append('file',file);if(detail.version.document_id)data.append('document_id',detail.version.document_id);
  const stamp=++generation;
  auditProgress={status:'uploading',progress:1,stage:'Загрузка исправленной версии'};
  page='new';render();window.scrollTo(0,0);
  try{
    const {data:authData,error:authError}=await client.auth.getSession();
    if(authError||!authData.session)throw Error('Войдите в кабинет снова');
    const job=await new Promise((resolve,reject)=>{
      const xhr=new XMLHttpRequest();xhr.open('POST','/api/audits/jobs');
      xhr.setRequestHeader('Authorization','Bearer '+authData.session.access_token);
      xhr.upload.onprogress=e=>{if(e.lengthComputable&&stamp===generation){auditProgress={status:'uploading',progress:Math.max(1,Math.round(e.loaded/e.total*5)),stage:'Загрузка исправленной версии'};render()}};
      xhr.onload=()=>{let payload={};try{payload=JSON.parse(xhr.responseText)}catch{};if(xhr.status>=200&&xhr.status<300)resolve(payload);else reject(Error(payload.detail||'Не удалось запустить повторную проверку'))};
      xhr.onerror=()=>reject(Error('Проблема с соединением при загрузке исправленного файла'));
      xhr.send(data);
    });
    auditProgress={status:'queued',progress:5,stage:'Исправленная версия в очереди'};render();
    while(stamp===generation){
      const jobState=await api('audits/jobs/'+job.job_id);
      auditProgress=jobState;render();
      if(jobState.status==='failed')return;
      if(jobState.status==='completed'){
        auditProgress=null;revisionDraft=null;
        await openAudit(jobState.audit_id);
        await loadHistory();
        return;
      }
      await new Promise(resolve=>setTimeout(resolve,600));
    }
  }catch(e){auditProgress={status:'failed',progress:100,stage:'Не удалось проверить исправленную версию',error:e.message};render()}
}
function downloadRevision(){
  const text=$('#revision-content')?.value;
  if(!text)return;
  const filename=revisionDraft.filename||detail.version.name;
  const extension=(filename.match(/\.[^.]+$/)||['.md'])[0];
  const base=filename.slice(0,-extension.length);
  const mime=extension.toLowerCase()==='.txt'?'text/plain':'text/markdown';
  const url=URL.createObjectURL(new Blob([text],{type:mime+';charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;
  link.download=filename===detail.version.name?`${base}_исправленный${extension}`:filename;
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function revisionView(){
  if(revisionLoading)return panel('Подготавливаю черновик','<p>Предложения строятся только из замечаний, исходных цитат и ваших ответов.</p>');
  if(!revisionDraft)return panel('Решить проблемы',`<p>Подготовьте предложения по замечаниям. Противоречивые правила останутся без изменений, пока вы не уточните решение.</p><p class="muted">Проверьте черновик, при необходимости отредактируйте текст и запустите аудит новой версии.</p><button class="btn primary" onclick="prepareRevision()">Решить проблемы</button>`);
  const patches=revisionDraft.applied||[];
  const sourceExt=(detail.version.name.match(/\.[^.]+$/)||[''])[0].toLowerCase();
  const converted=['.pdf','.docx'].includes(sourceExt);
  return panel('Предложенные изменения',`<p>${patches.length} точечных замен · ${(revisionDraft.unresolved||[]).length} вопросов оставлено вам</p>${converted?'<p class="notice">Для PDF/DOCX подготовлена редактируемая текстовая копия Markdown. Исходное форматирование файла не меняется.</p>':''}`)+
    (patches.length?patches.map(x=>`<details class="revision-patch"><summary>${esc(x.reason)}</summary><blockquote>${esc(x.source_quote)}</blockquote><p>Предлагаемая редакция</p><blockquote>${esc(x.replacement)}</blockquote></details>`).join(''):'<p>Безопасных однозначных замен не найдено.</p>')+
    ((revisionDraft.unresolved||[]).length?panel('Нужны ваши решения','<ul>'+revisionDraft.unresolved.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul>'):'')+
    (patches.length?`<form class="panel revision-form" onsubmit="submitRevision(event)"><label for="revision-content">Проверьте и отредактируйте новую версию</label><textarea id="revision-content" rows="18" required>${esc(revisionDraft.content)}</textarea><div class="actions"><button type="button" class="btn ghost" onclick="downloadRevision()">Скачать исправленный файл</button><button class="btn primary">Сохранить как новую версию и проверить</button><button type="button" class="btn ghost" onclick="revisionDraft=null;render()">Отменить черновик</button></div></form>`:'');
}

function auditView(){
  const r=detail.result, questions=r.clarifications||[];
  const criterionCount=assessedCriterionNames(r.quality_matrix||r.individual||[]).length;
  const defects=(r.defects||[]).slice().sort((a,b)=>(PRIORITY_RANK[String(b.severity||'').toLowerCase()]||0)-(PRIORITY_RANK[String(a.severity||'').toLowerCase()]||0));
  const defectCards=defects.map(d=>`<details class="finding-card"><summary><span class="tag warn">${esc(priorityName(d.severity))} · ${esc(d.id)}</span><strong>${esc(d.question||d.reason)}</strong><span class="muted small">${esc((d.ids||[]).join(' · '))}</span></summary><p><b>Что обнаружено:</b> ${esc(d.reason||'Нужно проверить связанное требование.')}</p><p><b>Что делать:</b> ${esc(priorityAction(d.severity))}.</p><p class="muted small">${d.status==='verified_defect'?'Подтверждённое противоречие':'Предполагаемая проблема — проверьте доказательства перед решением'}</p><details class="proof-details"><summary>Показать цитаты из документа</summary>${(d.evidence||[]).map(e=>`<blockquote>${esc(e.quote)}<footer>${esc(e.id)} · ${esc(e.location)}</footer></blockquote>`).join('')||'<p>Цитаты не приложены.</p>'}</details></details>`);
  const questionCards=questions.map(item=>`<details class="finding-card clarification-card"><summary><span class="tag">Нужно решение команды</span><strong>${esc(item.question)}</strong><span class="muted small">${esc((item.ids||[]).join(' · '))}</span></summary><p>В документе не хватает ответа на этот вопрос. Ответьте как владелец требования, затем запустите проверку новой версии.</p><button class="btn ghost" onclick="document.getElementById('clarifications-section').open=true;document.getElementById('clarifications-section').scrollIntoView({behavior:'smooth'})">Перейти к ответу</button></details>`);
  const findings=[...defectCards,...questionCards].join('')||panel('Замечаний нет','<p>В критериях с результатами агент замечаний не обнаружил.</p>');
  const scenarios=(r.scenarios||[]).map((item,index)=>`<details class="scenario-item"><summary><span class="tag">Сценарий ${index+1}</span><strong>${esc(item.ids.join(' · '))}</strong></summary><ol>${item.steps.map(step=>`<li>${esc(step)}</li>`).join('')}</ol></details>`).join('')||'<p>Сценариев в этом аудите нет.</p>';
  const clarifications=questions.map((item,index)=>`<article class="question-card"><div class="kicker">${esc(item.ids.join(' · '))}</div><h3>${esc(item.question)}</h3><form onsubmit="saveAnswer(event,${index})"><div class="field"><label for="answer-${index}">Ваше решение</label><textarea id="answer-${index}" name="answer" required maxlength="10000">${esc(detail.answers.find(answer=>answer.ordinal===index)?.answer||'')}</textarea></div><button class="btn ghost">Сохранить ответ</button></form></article>`).join('')||'<p>Открытых вопросов нет.</p>';
  return heading('Аудит · v'+detail.version.version,detail.version.name,esc(new Date(detail.created_at).toLocaleString('ru-RU')))+
    '<div class="audit-hub stack">'+auditOverview(r)+
    (/\.pdf$/i.test(detail.version.name)?`<section id="document-review-section" aria-label="Оригинал документа и результаты анализа">${reviewView(true)}</section>`:'')+
    embeddedReportView()+
    '<section class="audit-section"><div class="section-heading"><span class="kicker">01 / ПРИОРИТЕТЫ</span><h2>Что нужно решить</h2><p>Все найденные замечания и вопросы отсортированы от самых срочных. Откройте карточку, чтобы увидеть причину и цитаты. Подтверждённое противоречие проверено правилами; предполагаемую проблему нужно сверить с владельцем требования.</p><div class="priority-guide"><span><b>Критический</b> — блокирует дальнейшую работу.</span><span><b>Высокий</b> — решить до начала разработки.</span><span><b>Средний</b> — согласовать до фиксации требований.</span><span><b>Низкий</b> — можно разобрать после срочных проблем.</span><span><b>Открытый вопрос</b> — нужен ответ владельца требования.</span></div></div><div class="stack">'+findings+'</div></section>'+
    '<details class="audit-section matrix-disclosure"><summary><span class="kicker">02 / '+criterionCount+' КРИТЕРИЕВ С РЕЗУЛЬТАТОМ</span><h2>Матрица оценок</h2><p>Здесь показаны только критерии, по которым есть результат для этого файла.</p></summary>'+qualityMatrix(r)+'</details>'+
    '<details class="audit-section"><summary><span class="kicker">03 / ИСХОДНЫЕ ПУНКТЫ</span><h2>Требования из документа</h2><p>Откройте пункт, чтобы увидеть его полный текст, оценку, причину и место в файле. Список отсортирован по приоритету.</p></summary>'+requirementsView(r)+'</details>'+
    '<details class="audit-section"><summary><span class="kicker">04 / СЦЕНАРИИ</span><h2>Как воспроизвести проблему</h2></summary><div class="stack">'+scenarios+'</div></details>'+
    '<details id="clarifications-section" class="audit-section"><summary><span class="kicker">05 / УТОЧНЕНИЯ</span><h2>Решения команды</h2><p>Сохранённые ответы учитываются в предложениях по новой версии.</p></summary><div class="stack">'+clarifications+'</div></details>'+
    '<section class="audit-section report-actions"><div><span class="kicker">06 / ОТЧЁТ</span><h2>Скачать результат</h2></div><div class="actions">'+btn('Визуальный отчёт',"downloadReport('html')",'ghost')+btn('Markdown',"downloadReport('md')",'ghost')+btn('JSON',"downloadReport('json')",'ghost')+btn('Скачать проверенную версию','downloadSource()','ghost')+'</div></section>'+
    '<section class="solve-cta"><div class="kicker">СЛЕДУЮЩИЙ ШАГ</div><h2>Готовы исправить документ?</h2><p>Агент подготовит черновик. Вы проверите изменения и только потом отправите новую версию на аудит.</p>'+btn('Решить проблемы',"document.getElementById('revision-section').scrollIntoView({behavior:'smooth'})",'primary','arrow')+'</section>'+
    '<section id="revision-section" class="audit-section revision-section"><span class="kicker">07 / НОВАЯ ВЕРСИЯ</span>'+revisionView()+'</section></div>'+auditAssistantView();
}
async function saveAnswer(event,i){
  event.preventDefault();const row=detail,answer=event.target.elements.answer.value.trim();
  try{await api(`audits/${row.id}/answers/${i}`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({answer})});
    row.answers=row.answers.filter(a=>a.ordinal!==i).concat({ordinal:i,answer});if(detail===row)message('Ответ сохранён');
  }catch(e){message(e.message)}
}
function reviewItems(){
  if(!reviewData)return [];
  return [
    ...(reviewData.defects||[]).map(item=>({kind:'defect',data:item})),
    ...(reviewData.clarifications||[]).map(item=>({kind:'clarification',data:item}))
  ];
}
async function openDocumentReview(){
  if(!/\.pdf$/i.test(detail?.version?.name||'')){message('Document Review сейчас работает с PDF');return}
  page='audit';reviewData=null;reviewPdf=null;reviewError='';reviewLoading=true;
  reviewPageNumber=1;selectedReviewItem=0;selectedReviewEvidence=0;selectedReviewRequirementId=null;reviewSuggestions={};reviewAccepted=[];reviewDraftContent=null;reviewDraftFilename='';reviewGenerating='';reviewRejected={};reviewEditing={};render();
  try{
    reviewData=await api(`audits/${detail.id}/review-data`);
    const {data,error}=await client.auth.getSession();
    if(error||!data.session)throw Error('Войдите в кабинет снова');
    const response=await fetch(`/api/audits/${detail.id}/source`,{headers:{Authorization:'Bearer '+data.session.access_token}});
    if(!response.ok)throw Error('Не удалось открыть исходный PDF');
    const pdfjs=window.synPdfjs||(window.synPdfjs=await import('/static/vendor/pdf.mjs'));
    pdfjs.GlobalWorkerOptions.workerSrc='/static/vendor/pdf.worker.mjs';
    reviewPdf=await pdfjs.getDocument({data:new Uint8Array(await response.arrayBuffer())}).promise;
    reviewLoading=false;render();await renderReviewPage(1);
  }catch(e){reviewLoading=false;reviewError=e.message;render()}
}
async function renderReviewPage(number){
  if(!reviewPdf)return;
  reviewPageNumber=Math.max(1,Math.min(reviewPdf.numPages,Number(number)||1));
  const pdfPage=await reviewPdf.getPage(reviewPageNumber);
  const viewport=pdfPage.getViewport({scale:reviewScale});
  const canvas=$('#review-pdf-canvas');if(!canvas)return;
  const outputScale=window.devicePixelRatio||1,context=canvas.getContext('2d');
  canvas.width=Math.floor(viewport.width*outputScale);canvas.height=Math.floor(viewport.height*outputScale);
  canvas.style.width=viewport.width+'px';canvas.style.height=viewport.height+'px';
  const shell=$('#review-page-shell');shell.style.width=viewport.width+'px';shell.style.height=viewport.height+'px';
  const pageInput=$('#review-page-number');if(pageInput)pageInput.value=reviewPageNumber;
  const counter=$('#review-page-count');if(counter)counter.textContent='/ '+reviewPdf.numPages;
  document.querySelectorAll('.review-page-chip').forEach(chip=>chip.classList.toggle('active',Number(chip.dataset.page)===reviewPageNumber));
  await pdfPage.render({canvasContext:context,viewport,transform:outputScale!==1?[outputScale,0,0,outputScale,0,0]:null}).promise;
  drawReviewHighlights();
}
function reviewItemEvidence(item){
  if(!item||!reviewData)return [];
  if(item.kind==='defect')return (reviewData.pdf_evidence||[]).filter(x=>x.kind==='defect'&&x.defect_id===item.data.id);
  const ids=new Set(item.data.ids||[]);
  return (reviewData.pdf_evidence||[]).filter(x=>x.kind==='clarification'&&ids.has(x.requirement_id));
}
function reviewTone(item){
  if(item.kind==='clarification')return 'cyan';
  const defect=item.data;
  if(defect.status==='verified_defect'&&defect.severity==='critical')return 'red';
  if(defect.severity==='high'||(defect.status==='potential_defect'&&defect.severity==='critical'))return 'orange';
  return 'yellow';
}
function reviewIssueKey(item,index){return item.kind==='defect'?item.data.id:(item.data.defect_id||`question-${index}`)}
async function requestReviewSuggestion(itemIndex,avoid=[]){
  const item=reviewItems()[itemIndex];if(!item)return;
  const key=reviewIssueKey(item,itemIndex),defectId=item.kind==='defect'?item.data.id:item.data.defect_id;
  if(!defectId){message('Ответьте на уточнение перед подготовкой исправления');return}
  reviewGenerating=key;const detailPanel=$('#review-detail');if(detailPanel)detailPanel.innerHTML=reviewDetailView();
  try{
    const draft=await api(`audits/${detail.id}/revision-draft`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({defect_id:defectId,avoid_replacements:avoid})});
    if(reviewDraftContent===null){reviewDraftContent=draft.source_content;reviewDraftFilename=draft.filename}
    const previous=reviewSuggestions[key]||[];
    reviewSuggestions[key]=previous.concat((draft.applied||[]).map(p=>({...p,state:'pending'})));
    if(!reviewSuggestions[key].length)message((draft.unresolved||[])[0]||'Для этого замечания не получилось подготовить точную замену');
  }catch(e){message(e.message)}
  finally{reviewGenerating='';const panel=$('#review-detail');if(panel)panel.innerHTML=reviewDetailView()}
}
function acceptReviewPatch(itemIndex,patchIndex){
  const item=reviewItems()[itemIndex];if(!item)return;
  const key=reviewIssueKey(item,itemIndex),patch=reviewSuggestions[key]?.[patchIndex];if(!patch)return;
  const editor=$(`#review-replacement-${patchIndex}`),replacement=editor?.value??patch.replacement;
  if(!replacement.trim()){message('Предлагаемая формулировка не может быть пустой');return}
  if(reviewDraftContent===null){message('Сначала загрузите черновик исправлений');return}
  if(reviewDraftContent.split(patch.source_quote).length-1!==1){message('Цитата изменилась или встречается несколько раз. Это исправление не добавлено в черновик.');return}
  reviewDraftContent=reviewDraftContent.replace(patch.source_quote,replacement);
  patch.replacement=replacement;patch.state='accepted';reviewAccepted.push({...patch,issueKey:key});
  const panel=$('#review-detail');if(panel)panel.innerHTML=reviewDetailView();
  drawReviewHighlights();
}
function rejectReviewPatch(itemIndex,patchIndex){
  const item=reviewItems()[itemIndex];if(!item)return;
  const key=reviewIssueKey(item,itemIndex),patch=reviewSuggestions[key]?.[patchIndex];if(!patch)return;
  patch.state='rejected';reviewRejected[key]=[...(reviewRejected[key]||[]),patch.replacement];
  const panel=$('#review-detail');if(panel)panel.innerHTML=reviewDetailView();
}
function editReviewPatch(itemIndex,patchIndex){
  const item=reviewItems()[itemIndex];if(!item)return;
  const key=reviewIssueKey(item,itemIndex);reviewEditing[`${key}:${patchIndex}`]=true;
  const panel=$('#review-detail');if(panel)panel.innerHTML=reviewDetailView();
}
function requestAlternative(itemIndex,patchIndex){
  const item=reviewItems()[itemIndex];if(!item)return;
  const key=reviewIssueKey(item,itemIndex),patch=reviewSuggestions[key]?.[patchIndex];
  requestReviewSuggestion(itemIndex,[...(reviewRejected[key]||[]),...(reviewSuggestions[key]||[]).map(p=>p.replacement)]);
}
function downloadReviewDraft(){
  if(!reviewDraftContent||!reviewAccepted.length)return;
  const url=URL.createObjectURL(new Blob([reviewDraftContent],{type:'text/markdown;charset=utf-8'})),a=document.createElement('a');
  a.href=url;a.download=reviewDraftFilename||'SYN_AI_исправленная_версия.md';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function reopenReviewDraft(){
  if(!reviewDraftContent||!reviewAccepted.length)return;
  revisionDraft={filename:reviewDraftFilename,content:reviewDraftContent,applied:reviewAccepted,unresolved:[]};
  page='audit';render();setTimeout(()=>$('#revision-section')?.scrollIntoView({behavior:'smooth'}),40);
}
function reviewRepairView(item,itemIndex){
  const key=reviewIssueKey(item,itemIndex),defectId=item.kind==='defect'?item.data.id:item.data.defect_id;
  const proposals=reviewSuggestions[key]||[];
  const intro=item.kind==='clarification'&&!defectId?'Сначала сохраните ответ на уточнение, иначе агент не будет выбирать бизнес-правило за вас.':'Предложение будет применено только к отдельному черновику.';
  const action=defectId?`<button class="btn primary" onclick="requestReviewSuggestion(${itemIndex},reviewRejected['${key}']||[])" ${reviewGenerating===key?'disabled':''}>${reviewGenerating===key?'Готовлю вариант…':proposals.length?'Предложить ещё вариант':'Предложить исправление'}</button>`:'';
  const cards=proposals.map((p,i)=>`<article class="rewrite-proposal"><div class="proposal-label">${esc(p.state==='accepted'?'ПРИНЯТО В ЧЕРНОВИК':p.state==='rejected'?'ОТКЛОНЕНО':'ПРЕДЛОЖЕНИЕ SYN.AI')}</div><div class="rewrite-columns"><div><small>ИСХОДНЫЙ ТЕКСТ · ${esc(p.defect_id||item.data.id||'')}</small><blockquote>${esc(p.source_quote)}</blockquote></div><div><small>НОВАЯ ФОРМУЛИРОВКА</small><textarea id="review-replacement-${i}" rows="4" ${reviewEditing[`${key}:${i}`]?'':'readonly'}>${esc(p.replacement)}</textarea></div></div><p>${esc(p.reason)}</p>${p.state==='pending'?`<div class="actions"><button class="btn primary" onclick="acceptReviewPatch(${itemIndex},${i})">Принять</button><button class="btn ghost" onclick="rejectReviewPatch(${itemIndex},${i})">Отклонить</button><button class="btn ghost" onclick="editReviewPatch(${itemIndex},${i})">Редактировать</button><button class="btn ghost" onclick="requestAlternative(${itemIndex},${i})">Другое предложение</button></div>`:''}</article>`).join('');
  return `<section class="review-rewrite"><div class="review-rewrite-head"><h3>Предложение исправления</h3><p>${intro}</p>${action}</div>${cards}${reviewAccepted.length?`<div class="review-draft-actions"><strong>Черновик · ${reviewAccepted.length} принято</strong><span>${esc(reviewDraftFilename)}</span><div class="actions"><button class="btn ghost" onclick="downloadReviewDraft()">Скачать черновик</button><button class="btn primary" onclick="reopenReviewDraft()">Перепроверить исправления</button></div></div>`:''}</section>`;
}
function drawReviewHighlights(){
  const layer=$('#review-highlight-layer');if(!layer||!reviewData)return;
  const items=reviewItems();layer.innerHTML='';
  const issueEvidence=(reviewData.pdf_evidence||[]).filter(e=>e.kind==='defect'||e.kind==='clarification');
  const visibleIssueRequirements=new Set(issueEvidence.filter(e=>(e.bounding_boxes||[]).some(box=>box.page_number===reviewPageNumber)).map(e=>e.requirement_id));
  for(const evidence of (reviewData.pdf_evidence||[]).filter(e=>e.kind==='requirement'&&!visibleIssueRequirements.has(e.requirement_id))){
    for(const box of evidence.bounding_boxes||[]){
      if(box.page_number!==reviewPageNumber)continue;
      const mark=document.createElement('button');mark.type='button';
      mark.className=`review-highlight scanned ${selectedReviewRequirementId===evidence.requirement_id?'selected':''}`;
      mark.style.left=(box.x*100)+'%';mark.style.top=(box.y*100)+'%';
      mark.style.width=(box.width*100)+'%';mark.style.height=(box.height*100)+'%';
      mark.title=`${evidence.requirement_id} · Просканированный пункт · точная цитата найдена`;
      mark.setAttribute('aria-label',mark.title);mark.onclick=()=>selectScannedRequirement(evidence.requirement_id);layer.append(mark);
    }
  }
  for(const [itemIndex,item] of items.entries())for(const [evidenceIndex,evidence] of reviewItemEvidence(item).entries()){
    for(const box of evidence.bounding_boxes||[]){
      if(box.page_number!==reviewPageNumber)continue;
      const mark=document.createElement('button');mark.type='button';
      const selected=itemIndex===selectedReviewItem&&evidenceIndex===selectedReviewEvidence;
      mark.className=`review-highlight ${reviewTone(item)} ${selected?'selected':''}`;
      mark.style.left=(box.x*100)+'%';mark.style.top=(box.y*100)+'%';
      mark.style.width=(box.width*100)+'%';mark.style.height=(box.height*100)+'%';
      mark.title=`${item.data.id||'Уточнение'} · ${evidence.reason||item.data.reason||item.data.question||'Фрагмент источника'}`;
      mark.setAttribute('aria-label',mark.title);
      mark.onclick=()=>selectReviewItem(itemIndex,evidenceIndex);
      layer.append(mark);
    }
  }
}
function reviewPageCoverage(){
  const pages=new Map();
  const ensure=number=>{if(!pages.has(number))pages.set(number,{requirements:new Set(),findings:new Set(),marks:0});return pages.get(number)};
  for(const evidence of (reviewData?.pdf_evidence||[]).filter(e=>e.kind==='requirement')){
    for(const box of evidence.bounding_boxes||[]){
      const number=Number(box.page_number);if(!number)continue;
      const page=ensure(number);page.requirements.add(evidence.requirement_id);page.marks++;
    }
  }
  for(const evidence of (reviewData?.pdf_evidence||[]).filter(e=>e.kind==='defect'||e.kind==='clarification')){
    for(const box of evidence.bounding_boxes||[]){
      const number=Number(box.page_number);if(!number)continue;
      const page=ensure(number);page.findings.add(evidence.defect_id||evidence.requirement_id);page.marks++;
    }
  }
  return [...pages.entries()].sort((a,b)=>a[0]-b[0]).map(([number,page])=>({number,requirements:page.requirements.size,findings:page.findings.size,marks:page.marks}));
}
async function jumpToReviewPage(number){
  const items=reviewItems();
  const itemIndex=items.findIndex(item=>reviewItemEvidence(item).some(e=>e.bounding_boxes?.some(box=>Number(box.page_number)===Number(number))));
  if(itemIndex<0){
    const source=(reviewData?.pdf_evidence||[]).find(e=>e.kind==='requirement'&&e.bounding_boxes?.some(box=>Number(box.page_number)===Number(number)));
    if(source){await selectScannedRequirement(source.requirement_id);await renderReviewPage(number);drawReviewHighlights();return}
    await renderReviewPage(number);return;
  }
  selectedReviewRequirementId=null;
  const evidenceIndex=reviewItemEvidence(items[itemIndex]).findIndex(e=>e.bounding_boxes?.some(box=>Number(box.page_number)===Number(number)));
  selectedReviewItem=itemIndex;selectedReviewEvidence=Math.max(0,evidenceIndex);
  const detailPanel=$('#review-detail');if(detailPanel)detailPanel.innerHTML=reviewDetailView();
  await renderReviewPage(number);drawReviewHighlights();
  const evidence=reviewItemEvidence(items[itemIndex])[selectedReviewEvidence];
  const box=evidence?.bounding_boxes?.find(item=>Number(item.page_number)===Number(number));
  const shell=$('#review-page-shell'),scroll=$('#review-pdf-scroll');
  if(box&&shell&&scroll)scroll.scrollTo({top:shell.offsetTop+box.y*shell.clientHeight-80,behavior:'smooth'});
}
function selectScannedRequirement(requirementId){
  const source=(reviewData?.pdf_evidence||[]).find(e=>e.kind==='requirement'&&e.requirement_id===requirementId);
  if(!source)return;
  selectedReviewRequirementId=requirementId;selectedReviewItem=-1;selectedReviewEvidence=0;
  const detailPanel=$('#review-detail');if(detailPanel)detailPanel.innerHTML=reviewDetailView();
  drawReviewHighlights();
}
async function selectReviewItem(index,evidenceIndex=0){
  selectedReviewItem=index;selectedReviewEvidence=evidenceIndex;selectedReviewRequirementId=null;
  const detailPanel=$('#review-detail');if(detailPanel)detailPanel.innerHTML=reviewDetailView();
  drawReviewHighlights();
  const evidence=reviewItemEvidence(reviewItems()[index])[evidenceIndex];
  const firstBox=evidence?.bounding_boxes?.[0];
  if(firstBox){await renderReviewPage(firstBox.page_number);drawReviewHighlights();
    const shell=$('#review-page-shell'),scroll=$('#review-pdf-scroll');
    if(shell&&scroll)scroll.scrollTo({top:shell.offsetTop+firstBox.y*shell.clientHeight-80,behavior:'smooth'});
  }
}
async function selectReviewEvidence(itemIndex,evidenceIndex){
  selectedReviewEvidence=evidenceIndex;selectedReviewRequirementId=null;
  const evidence=reviewItemEvidence(reviewItems()[itemIndex])[evidenceIndex];
  if(evidence?.page_number)await renderReviewPage(evidence.page_number);
  const detailPanel=$('#review-detail');if(detailPanel)detailPanel.innerHTML=reviewDetailView();
  drawReviewHighlights();
  const box=evidence?.bounding_boxes?.[0],shell=$('#review-page-shell'),scroll=$('#review-pdf-scroll');
  if(box&&shell&&scroll)scroll.scrollTo({top:shell.offsetTop+box.y*shell.clientHeight-80,behavior:'smooth'});
}
function resizeReviewStart(event){
  event.preventDefault();const grid=$('#review-grid');if(!grid)return;
  const vertical=matchMedia('(max-width:700px)').matches;
  const move=e=>{const rect=grid.getBoundingClientRect();
    if(vertical){const percent=(e.clientY-rect.top)/rect.height*100;grid.style.setProperty('--review-top',Math.max(35,Math.min(78,percent))+'%')}
    else{const percent=(e.clientX-rect.left)/rect.width*100;grid.style.setProperty('--review-left',Math.max(30,Math.min(72,percent))+'%')}};
  const end=()=>{window.removeEventListener('pointermove',move);window.removeEventListener('pointerup',end)};
  window.addEventListener('pointermove',move);window.addEventListener('pointerup',end,{once:true});
}
function reviewZoom(delta){reviewScale=Math.max(.55,Math.min(2.5,reviewScale+delta));renderReviewPage(reviewPageNumber)}
function reviewFullscreen(){const root=$('#document-review-root');if(!document.fullscreenElement)root?.requestFullscreen?.();else document.exitFullscreen?.()}
function reviewItemsMarkup(){
  const items=reviewItems();
  if(!items.length)return '<div class="review-empty">Замечаний и вопросов к этому документу нет.</div>';
  return items.map((item,index)=>{
    const d=item.data,isClarification=item.kind==='clarification',tone=reviewTone(item);
    const title=isClarification?d.question:(d.question||d.reason||d.type);
    const status=isClarification?'Нужно уточнение':d.status==='verified_defect'?'Подтверждено':'Потенциальная проблема';
    const refs=reviewItemEvidence(item),located=refs.some(x=>(x.bounding_boxes||[]).length);
    return `<button class="review-finding ${tone} ${index===selectedReviewItem?'active':''}" onclick="selectReviewItem(${index})"><span class="review-finding-top"><b>${esc(isClarification?'ВОПРОС':d.id||'ЗАМЕЧАНИЕ')}</b><small>${esc(status)}</small></span><strong>${esc(title)}</strong><span class="review-finding-bottom">${esc((d.ids||[]).join(' · '))}<small>${located?'Есть точная подсветка':'Координаты не подтверждены'}</small></span></button>`;
  }).join('');
}
function reviewPageCoverageMarkup(){
  const pages=reviewPageCoverage();
  if(!pages.length)return '<section class="review-coverage empty"><strong>Координаты источников не подтверждены</strong><span>Аудитные выводы и полный список замечаний остаются доступны ниже.</span></section>';
  const scanned=new Set((reviewData?.pdf_evidence||[]).filter(e=>e.kind==='requirement'&&e.bounding_boxes?.length).map(e=>e.requirement_id)).size;
  const totalRequirements=(reviewData?.requirements||[]).length;
  const findings=new Set((reviewData?.pdf_evidence||[]).filter(e=>(e.kind==='defect'||e.kind==='clarification')&&e.bounding_boxes?.length).map(e=>e.defect_id||e.requirement_id)).size;
  const totalFindings=reviewItems().length;
  return `<section class="review-coverage" aria-label="Карта найденных мест"><div class="review-coverage-title"><strong>Карта сканирования</strong><span>${scanned} из ${totalRequirements} цитат привязано · ${findings} из ${totalFindings} замечаний с точными координатами</span></div><div class="review-page-map">${pages.map(page=>`<button data-page="${page.number}" class="review-page-chip ${page.number===reviewPageNumber?'active':''}" onclick="jumpToReviewPage(${page.number})"><b>Страница ${page.number}</b><span>${page.requirements} требований · ${page.findings} замечаний · ${page.marks} фрагментов</span></button>`).join('')}</div><div class="review-legend"><span><i class="scanned"></i>Источник требования найден</span><span><i class="red"></i>Подтверждённый конфликт</span><span><i class="orange"></i>Потенциальная проблема</span><span><i class="yellow"></i>Нужна проверка</span><span><i class="cyan"></i>Нужно уточнение</span></div></section>`;
}
function reviewComparisonView(){
  const comparison=reviewData?.comparison;if(!comparison)return '';
  return `<section class="review-comparison"><div><span class="kicker">СРАВНЕНИЕ ВЕРСИЙ</span><strong>v${comparison.previous_version} → v${comparison.current_version}</strong></div><div class="review-comparison-stats"><span>${comparison.resolved} устранено</span><span>${comparison.remaining} осталось</span><span>${comparison.new} новых</span></div><small>${esc(comparison.before_readiness||'—')} → ${esc(comparison.after_readiness||'—')}</small></section>`;
}
function reviewDetailView(){
  if(selectedReviewRequirementId){
    const source=(reviewData?.pdf_evidence||[]).find(e=>e.kind==='requirement'&&e.requirement_id===selectedReviewRequirementId);
    const requirement=(reviewData?.requirements||[]).find(item=>item.id===selectedReviewRequirementId);
    if(source)return `<article class="review-detail-card scanned-detail"><div class="review-detail-top"><span class="review-status scanned-status">ИСТОЧНИК НАЙДЕН</span><span>${esc(source.page_number?'стр. '+source.page_number:'—')}</span></div><h2>${esc(requirement?.original_id||source.requirement_id)}</h2><p>Агент нашёл этот пункт в исходном документе и включил его в оценку качества.</p><section><h3>Точная цитата</h3><div class="review-quotes"><blockquote class="review-quote">${esc(source.exact_quote||source.quote||'Текст источника не подтверждён')}</blockquote></div></section><section><h3>Проверенные критерии</h3><p>${esc(source.criterion||'Оценки см. в матрице качества ниже на странице результата.')}</p></section><section><h3>Место в документе</h3><p>${esc(source.location||'Страница не подтверждена')}</p></section></article>`;
  }
  const item=reviewItems()[selectedReviewItem];if(!item)return '<p class="review-empty">Выберите замечание для разбора.</p>';
  const d=item.data,clarification=item.kind==='clarification',tone=reviewTone(item);
  const evidence=reviewItemEvidence(item),requirements=(reviewData.requirements||[]).filter(x=>(d.ids||[]).includes(x.id));
  const requirementButtons=evidence.map((e,i)=>`<button class="review-quote ${i===selectedReviewEvidence?'active':''}" onclick="selectReviewEvidence(${selectedReviewItem},${i})"><span>${esc(e.requirement_id||e.id)} · стр. ${esc(e.page_number||'—')}</span><blockquote>${esc(e.exact_quote||e.quote||'Источник не подтверждён')}</blockquote>${e.bounding_boxes?.length?'':'<small>Точное расположение не найдено; фрагмент не подсвечивается.</small>'}</button>`).join('');
  const related=requirements.map(req=>`<article class="related-requirement"><button onclick="selectReviewEvidence(${selectedReviewItem},${Math.max(0,evidence.findIndex(e=>e.requirement_id===req.id))})">${esc(req.original_id||req.id)} ↗</button><p>${esc(req.quote)}</p><small>${esc(req.location)}</small></article>`).join('');
  const linkedChecks=(reviewData.formal_checks||[]).filter(x=>(d.ids||[]).every(id=>x.ids.includes(id)));
  const numeric=linkedChecks.find(x=>x.constraints?.length);
  const scenarios=(reviewData.scenarios||[]).filter(x=>(d.ids||[]).every(id=>x.ids.includes(id)));
  const consequence=d.impact|| (d.status==='verified_defect'?'Правила не имеют совместного допустимого результата.':'Команды могут реализовать или проверить это требование по-разному.');
  const method=d.method||evidence[0]?.method||'LLM';
  return `<article class="review-detail-card ${tone}"><div class="review-detail-top"><span class="review-status ${tone}">${esc(clarification?'НУЖНО УТОЧНИТЬ':d.status==='verified_defect'?'ПОДТВЕРЖДЁННЫЙ ДЕФЕКТ':'ПОТЕНЦИАЛЬНАЯ ПРОБЛЕМА')}</span><span>${esc(d.severity||'—')}</span></div><h2>${esc(clarification?d.question:(d.type||'Проблема требования'))}</h2><p>${esc(d.reason||d.question||'Требуется уточнение формулировки.')}</p><div class="review-facts"><div><small>ДЕФЕКТ</small><b>${esc(d.id||'—')}</b></div><div><small>КРИТЕРИЙ</small><b>${esc(d.criterion||d.type||'Уточнение')}</b></div><div><small>МЕТОД</small><b>${esc(method)}</b></div></div><section><h3>Почему это важно</h3><p>${esc(consequence)}</p></section><section><h3>Источник</h3><div class="review-quotes">${requirementButtons||'<p>Цитата не подтверждена в PDF.</p>'}</div></section>${numeric?reviewNumericChart(numeric):scenarios.length?reviewLogicFlow(scenarios[0]):''}<section><h3>Связанные требования</h3><div class="review-related">${related||'<p>Связанных пунктов нет.</p>'}</div></section><section class="review-recommendation"><h3>Что сделать</h3><p>${esc(d.question||'Уточнить формулировку с владельцем требования, затем повторно проверить документ.')}</p></section></article>${reviewRepairView(item,selectedReviewItem)}`;
}
function reviewNumericChart(check){
  const values=(check.constraints||[]).map((text,index)=>{const m=text.match(/([x\w]+)\s*(≤|≥|<|>)\s*(\d+)/);return m?{label:check.ids[index]||`Правило ${index+1}`,op:m[2],value:Number(m[3]),raw:text}:null}).filter(Boolean);
  if(!values.length)return '';
  const min=Math.min(...values.map(x=>x.value)),max=Math.max(...values.map(x=>x.value)),span=Math.max(1,max-min);
  return `<section class="review-graph"><h3>Границы правил</h3><p>Числовые условия, извлечённые из доказанных правил</p><div class="number-line">${values.map(v=>`<div class="number-rule" style="left:${20+(v.value-min)/span*60}%"><i></i><span>${esc(v.label)}</span><b>${esc(v.op)} ${v.value.toLocaleString('ru-RU')}</b></div>`).join('')}<div class="number-axis"><span>${min.toLocaleString('ru-RU')}</span><span>${max.toLocaleString('ru-RU')}</span></div></div></section>`;
}
function reviewLogicFlow(scenario){
  return `<section class="review-graph"><h3>Схема проверки конфликта</h3><div class="logic-flow">${(scenario.steps||[]).map((step,i)=>`<div><b>${String(i+1).padStart(2,'0')}</b><span>${esc(step)}</span></div>`).join('<i>↓</i>')}</div></section>`;
}
function reviewView(embedded=false){
  const pct=reviewLoading?30:100;
  return `<link rel="stylesheet" href="/static/document-review.css"><section id="document-review-root" class="document-review ${embedded?'embedded-review':''}"><header class="review-header">${embedded?'<div><span class="kicker">ОРИГИНАЛ ДОКУМЕНТА + РЕЗУЛЬТАТЫ</span><strong>Все выводы проверки связаны с местами в исходном PDF</strong></div>':'<div><span class="kicker">DOCUMENT REVIEW</span><strong>'+esc(detail.version.name)+'</strong></div>'}<button class="btn ghost" onclick="reviewFullscreen()">⛶ Полный экран</button></header>${reviewError?`<div class="notice">${esc(reviewError)}</div>`:''}<div id="review-grid" class="review-grid"><section class="review-pdf"><header class="review-toolbar"><button class="btn ghost" aria-label="Предыдущая страница" title="Предыдущая страница" onclick="reviewPageNumber--;renderReviewPage(reviewPageNumber)" ${reviewPageNumber<=1?'disabled':''}>‹</button><label>Стр. <input id="review-page-number" type="number" min="1" value="${reviewPageNumber}" onchange="renderReviewPage(this.value)"><span id="review-page-count">/ ${reviewPdf?.numPages||'—'}</span></label><button class="btn ghost" aria-label="Следующая страница" title="Следующая страница" onclick="reviewPageNumber++;renderReviewPage(reviewPageNumber)" ${reviewPdf&&reviewPageNumber>=reviewPdf.numPages?'disabled':''}>›</button><span class="toolbar-spacer"></span><button class="btn ghost" aria-label="Уменьшить масштаб" onclick="reviewZoom(-.15)">−</button><span>${Math.round(reviewScale*100)}%</span><button class="btn ghost" aria-label="Увеличить масштаб" onclick="reviewZoom(.15)">+</button></header><div id="review-pdf-scroll" class="review-pdf-scroll">${reviewLoading?`<div class="review-loading"><div class="review-spinner"></div><strong>Открываем оригинальный PDF</strong><p>${pct}%</p></div>`:reviewPdf?'<div id="review-page-shell" class="review-page-shell"><canvas id="review-pdf-canvas"></canvas><div id="review-highlight-layer" class="review-highlight-layer"></div></div>':'<div class="review-loading">PDF не загружен</div>'}</div></section><div class="review-resizer" role="separator" aria-label="Изменить ширину панелей" onpointerdown="resizeReviewStart(event)"></div><aside class="review-analysis"><div class="review-analysis-head"><div><span class="kicker">РЕЗУЛЬТАТЫ АУДИТА</span><h2>Разбор документа</h2></div><span class="review-count">${reviewItems().length}</span></div>${reviewData?reviewComparisonView():''}${reviewData?reviewPageCoverageMarkup():''}<div class="review-finding-list">${reviewLoading?'':reviewItemsMarkup()}</div><div id="review-detail" class="review-detail">${reviewData?reviewDetailView():'<div class="review-empty">Результаты загрузятся рядом с документом.</div>'}</div></aside></div></section>`;
}
async function downloadReport(ext){
  const row=detail;
  try{const body=ext==='json'?JSON.stringify(row.result,null,2):await api('audits/'+row.id+(ext==='html'?'/report.html':'/report'),{},true);
    const a=document.createElement('a'),url=URL.createObjectURL(new Blob([body],{type:({md:'text/markdown',html:'text/html',json:'application/json'})[ext]}));
    a.href=url;a.download='audit-'+row.id+'.'+ext;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){message(e.message)}
}
async function downloadSource(){
  try{
    const {data,error}=await client.auth.getSession();
    if(error||!data.session)throw Error('Войдите в кабинет снова');
    const response=await fetch('/api/audits/'+detail.id+'/source',{headers:{Authorization:'Bearer '+data.session.access_token}});
    if(!response.ok){const problem=await response.json().catch(()=>({}));throw Error(problem.detail||'Не удалось скачать версию документа')}
    const blob=await response.blob(),url=URL.createObjectURL(blob),link=document.createElement('a');
    const disposition=response.headers.get('Content-Disposition')||'';
    const encoded=disposition.match(/filename\*=UTF-8''([^;]+)/i);
    link.href=url;link.download=encoded?decodeURIComponent(encoded[1]):detail.version.name;link.click();
    setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch(e){message(e.message)}
}
function render(){
  cancelAnimationFrame(animation);
  document.body.classList.toggle('workspace-mode', !['landing','signup','login'].includes(page));
  if(page==='landing'){app.innerHTML=landing();startOrb();motionLanding();return;}
  if(page==='signup'||page==='login'){app.innerHTML=auth();return;}
  const content=page==='audit'?auditView():page==='new'?upload():page==='settings'?settingsView():historyView();
  app.innerHTML=workspace(content);
  if(page==='audit')hydrateEmbeddedReport();
}
async function init(){
  render();
  const config=await fetch('/api/config').then(r=>r.json());mode=config.mode;
  client=supabase.createClient(config.url,config.key);
  client.auth.onAuthStateChange((event,next)=>{
    const changed=session?.user.id!==next?.user.id;session=next;
    if(changed){records=[];detail=null;active=null;hasMore=false;historyError='';setTimeout(()=>go(session?'dashboard':'landing'),0);}
  });
}
init().catch(()=>message('Не удалось подключиться к серверу SYN.AI.'));
