const API = "";

const state = {
  videos: [],
  selectedId: null,
  segments: [],
  pollTimers: {}, // videoId -> intervalId (status or segments polling)
  scoringTriggered: new Set(), // videoId -> scoring já foi disparado (evita mostrar o stepper antes da hora)
  expandedNudge: new Set(), // segmentId -> painel de ajuste de tempo aberto (sobrevive a re-renders da lista)
  renderJobs: {}, // `${segmentId}:${variant}` -> último job de render (atualizado via SSE)
  autoDownload: new Set(), // jobIds pedidos nesta sessão: baixa sozinho quando terminar
  events: null, // EventSource do vídeo selecionado
  eventsVideoId: null,
  system: { native_picker: true },
};

// Variantes de exportação oferecidas no menu "Baixar" de cada corte.
const RENDER_VARIANTS = {
  reels: { label: "Reels 9:16 legendado", body: { layout: "vertical", subtitles: "burned", title: true } },
  original_subs: { label: "Original legendado", body: { layout: "original", subtitles: "burned", title: false } },
};

const REJECTION_REASON_LABEL = {
  duration_out_of_bounds: "Duração fora do intervalo",
  low_speech_density: "Pouca fala / muito silêncio",
  generic_opening_only: "Só saudação/abertura genérica",
  overlaps_higher_scored: "Sobrepõe um trecho melhor",
  low_local_score: "Score local baixo",
  redundant_with: "Conteúdo repetido (embeddings)",
  not_selected_by_claude: "Não escolhido pelo Claude",
};

const STEP_LABEL = {
  probe_metadata: "Leitura do vídeo",
  extract_audio: "Extração de áudio",
  preprocess_audio: "Pré-processamento",
  transcribe_audio: "Transcrição (Whisper)",
  generate_candidate_windows: "Segmentação",
  basic_filters: "Filtros básicos",
  local_scoring: "Scoring local",
  diversity_selection: "Diversidade (embeddings)",
  claude_ranking: "Ranking com Claude",
};

const BREAKDOWN_LABEL = {
  hook_score: "Gancho",
  completeness_score: "Completude",
  density_score: "Densidade",
  structure_score: "Estrutura",
  keyword_score: "Palavras-chave",
  question_score: "Pergunta",
  duration_score: "Duração",
  audio_score: "Energia do áudio",
};

// O scoring só "começou de fato" quando pelo menos um segmento já saiu de
// pending_scoring (basic_filters já commitou) — antes disso, todo segmento
// recém-gerado é pending_scoring, o que não significa que o funil rodou.
function isScoringInProgress(videoId, segments) {
  if (segments.length === 0) return false;
  const pending = segments.filter((s) => s.status === "pending_scoring").length;
  // pending === 0 significa que todo segmento já foi resolvido (filtrado,
  // descartado ou selecionado) — funil terminou, mesmo que scoringTriggered
  // ainda esteja marcado. Checar isso primeiro evita o estado nunca "esquecer"
  // que foi disparado (senão cai direto no scoringTriggered, que só se apaga
  // quando esta função retorna false — um ciclo que nunca se resolvia).
  if (pending === 0) return false;
  if (pending < segments.length) return true;
  return state.scoringTriggered.has(videoId);
}

const videoListEl = document.getElementById("video-list");
const contentEl = document.getElementById("content");
const pickBtn = document.getElementById("pick-btn");
const pickLabel = document.getElementById("pick-label");

const VIDEO_STATUS_LABEL = {
  uploaded: "Enviado",
  preprocessing: "Preparando",
  transcribing: "Transcrevendo",
  transcribed: "Transcrito",
  failed: "Falhou",
};

const SEGMENT_STATUS_LABEL = {
  pending_scoring: "Aguardando pontuação",
  filtered_out: "Removido (filtro básico)",
  sent_to_claude: "Enviado ao Claude",
  scored: "Pontuado",
  selected: "Selecionado",
  discarded: "Descartado",
  scoring_failed: "Falha na pontuação",
};

const FUNNEL_STAGE_LABEL = {
  totalSegments: "Segmentos gerados",
  afterBasicFilters: "Após filtros básicos",
  afterLocalScoring: "Após scoring local",
  afterDiversity: "Após diversidade",
  sentToClaude: "Enviados ao Claude",
  finalClips: "Clipes finais",
};

function escapeHtml(value) {
  if (value === null || value === undefined) return "";
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function formatTime(totalSeconds) {
  if (totalSeconds === null || totalSeconds === undefined) return "--:--";
  const s = Math.floor(totalSeconds % 60);
  const m = Math.floor(totalSeconds / 60) % 60;
  const h = Math.floor(totalSeconds / 3600);
  const pad = (n) => String(n).padStart(2, "0");
  return h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}`;
}

function formatDate(iso) {
  const d = new Date(iso);
  return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

function badge(kind, status) {
  const labels = kind === "video" ? VIDEO_STATUS_LABEL : SEGMENT_STATUS_LABEL;
  const label = labels[status] || status;
  return `<span class="badge badge-${escapeHtml(status)}">${escapeHtml(label)}</span>`;
}

async function apiFetch(path, options) {
  const res = await fetch(API + path, options);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch {
      /* resposta sem corpo JSON */
    }
    throw new Error(detail);
  }
  if (res.status === 204) return null;
  return res.json();
}

// ---------- Sidebar / lista de vídeos ----------

async function loadVideos({ preserveSelection = true } = {}) {
  try {
    const videos = await apiFetch("/videos");
    state.videos = videos;
    renderVideoList();
    if (!preserveSelection || state.selectedId === null) {
      if (videos.length > 0) selectVideo(videos[0].id);
    } else if (!videos.some((v) => v.id === state.selectedId)) {
      state.selectedId = videos.length > 0 ? videos[0].id : null;
      if (state.selectedId) selectVideo(state.selectedId);
      else renderEmptyState();
    }
    ensurePollingForVideos(videos);
  } catch (err) {
    videoListEl.innerHTML = `<p class="empty-hint">Erro ao carregar vídeos: ${escapeHtml(err.message)}</p>`;
  }
}

function renderVideoList() {
  if (state.videos.length === 0) {
    videoListEl.innerHTML = `<p class="empty-hint">Nenhum vídeo enviado ainda.</p>`;
    return;
  }
  videoListEl.innerHTML = state.videos
    .map(
      (v) => `
      <div class="video-item ${v.id === state.selectedId ? "active" : ""}" data-id="${v.id}">
        <div class="video-item-main">
          <div class="video-item-name">${escapeHtml(v.filename)}</div>
          <div class="video-item-meta">
            ${badge("video", v.status)}
            <span>${formatDate(v.created_at)}</span>
          </div>
        </div>
        <button class="video-item-delete" data-id="${v.id}" title="Remover vídeo">Remover</button>
      </div>`
    )
    .join("");

  videoListEl.querySelectorAll(".video-item-main").forEach((el) => {
    el.addEventListener("click", () => selectVideo(el.closest(".video-item").dataset.id));
  });
  videoListEl.querySelectorAll(".video-item-delete").forEach((el) => {
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      deleteVideo(el.dataset.id);
    });
  });
}

async function deleteVideo(videoId) {
  const video = state.videos.find((v) => v.id === videoId);
  const label = video ? video.filename : "este vídeo";
  if (!confirm(`Remover "${label}"? Isso apaga a transcrição e os segmentos do banco. Se o vídeo foi enviado via upload antigo, o arquivo copiado também é apagado — vídeos escolhidos pelo Finder não têm o arquivo original tocado.`)) {
    return;
  }

  try {
    await apiFetch(`/videos/${videoId}`, { method: "DELETE" });
  } catch (err) {
    alert(`Não foi possível remover: ${err.message}`);
    return;
  }

  state.videos = state.videos.filter((v) => v.id !== videoId);
  for (const key of [`status:${videoId}`, `segments:${videoId}`]) {
    if (state.pollTimers[key]) {
      clearInterval(state.pollTimers[key]);
      delete state.pollTimers[key];
    }
  }

  if (state.selectedId === videoId) {
    state.selectedId = state.videos.length > 0 ? state.videos[0].id : null;
    if (state.selectedId) await selectVideo(state.selectedId);
    else renderEmptyState();
  }

  renderVideoList();
}

function ensurePollingForVideos(videos) {
  for (const v of videos) {
    const inProgress = ["uploaded", "preprocessing", "transcribing"].includes(v.status);
    const key = `status:${v.id}`;
    if (inProgress && !state.pollTimers[key]) {
      state.pollTimers[key] = setInterval(() => pollVideoStatus(v.id), 3000);
    } else if (!inProgress && state.pollTimers[key]) {
      clearInterval(state.pollTimers[key]);
      delete state.pollTimers[key];
    }
  }
}

async function pollVideoStatus(videoId) {
  try {
    const video = await apiFetch(`/videos/${videoId}`);
    const idx = state.videos.findIndex((v) => v.id === videoId);
    if (idx >= 0) state.videos[idx] = { ...state.videos[idx], ...video };
    renderVideoList();
    if (!["uploaded", "preprocessing", "transcribing"].includes(video.status)) {
      clearInterval(state.pollTimers[`status:${videoId}`]);
      delete state.pollTimers[`status:${videoId}`];
    }
    // Com o SSE conectado, quem atualiza o detalhe do vídeo selecionado é ele.
    if (videoId === state.selectedId && !state.sseHealthy) renderDetail(video);
  } catch (err) {
    console.error("Erro ao consultar status do vídeo", err);
  }
}

// ---------- Detalhe do vídeo ----------

async function selectVideo(videoId) {
  state.selectedId = videoId;
  renderVideoList();
  connectEvents(videoId);
  try {
    const [video, segments] = await Promise.all([
      apiFetch(`/videos/${videoId}`),
      apiFetch(`/videos/${videoId}/segments`).catch(() => []),
    ]);
    await renderDetail(video, segments);
  } catch (err) {
    contentEl.innerHTML = `<div class="error-banner">Erro ao carregar vídeo: ${escapeHtml(err.message)}</div>`;
  }
}

function renderEmptyState() {
  contentEl.innerHTML = `<div class="empty-state"><p>Selecione um vídeo à esquerda ou envie um novo culto para começar.</p></div>`;
}

async function renderDetail(video, preloadedSegments = null) {
  const mediaUrl = `/videos/${video.id}/file`;
  const canSegment = video.status === "transcribed";

  let segments = preloadedSegments;
  if (segments === null) {
    segments = [];
    if (canSegment) {
      try {
        segments = await apiFetch(`/videos/${video.id}/segments`);
      } catch {
        segments = [];
      }
    }
  }
  state.segments = segments;

  const hasSegments = segments.length > 0;
  const pendingScoring = segments.filter((s) => s.status === "pending_scoring").length;
  const scoringInProgress = isScoringInProgress(video.id, segments);
  if (!scoringInProgress) state.scoringTriggered.delete(video.id);

  contentEl.innerHTML = `
    <div class="detail-header">
      <div>
        <h2 class="detail-title">${escapeHtml(video.filename)}</h2>
        <div class="detail-meta">
          ${badge("video", video.status)}
          ${video.duration_seconds ? `<span>${formatTime(video.duration_seconds)}</span>` : ""}
          ${video.width && video.height ? `<span>${video.width}×${video.height}</span>` : ""}
          <span>${formatDate(video.created_at)}</span>
        </div>
      </div>
    </div>

    ${video.error_message ? `<div class="error-banner">${escapeHtml(video.error_message)}</div>` : ""}
    <div id="action-error"></div>

    <div class="detail-grid">
      <div class="detail-left">
        ${
          canSegment
            ? `<div class="actions">
                 <button id="btn-segment" ${hasSegments ? "disabled" : ""}>
                   ${hasSegments ? "Segmentos gerados" : "1. Gerar segmentos"}
                 </button>
                 <button id="btn-score" class="primary" ${!hasSegments || pendingScoring === 0 || scoringInProgress ? "disabled" : ""}>
                   ${scoringInProgress ? "2. Pontuando…" : `2. Pontuar segmentos${pendingScoring > 0 ? ` (${pendingScoring})` : ""}`}
                 </button>
                 ${
                   hasSegments && pendingScoring === 0 && video.selection_funnel
                     ? `<span class="action-hint">Pontuação concluída — ${segments.filter((s) => s.status === "selected").length} clipes selecionados</span>`
                     : ""
                 }
               </div>`
            : ""
        }

        ${
          hasSegments
            ? `<h3 class="section-title">Segmentos (${segments.length})</h3>
               <div class="segments-list" id="segments-list"></div>`
            : `<p class="empty-hint">Os segmentos aparecem aqui assim que forem gerados.</p>`
        }
      </div>

      <div class="detail-right">
        ${
          video.status === "transcribed" || video.status === "failed"
            ? `<div class="player-wrap"><video id="player" controls preload="metadata" src="${mediaUrl}"></video></div>`
            : `<div class="player-wrap player-placeholder">
                 <div class="action-hint">Processando vídeo… o player e as ações de corte aparecem assim que a transcrição terminar.</div>
                 ${renderStepper(INGEST_STEPS, ingestStageIndex(video.status), {
                   progressWithinStep: video.status === "transcribing" ? (video.transcription_progress ?? 0) : null,
                 })}
               </div>`
        }

        ${
          video.status === "transcribed" && video.transcript_preview
            ? `<div class="transcript-wrap">
                 <div class="transcript-box" id="transcript-full">${escapeHtml(video.transcript_preview)}…</div>
                 <button type="button" class="transcript-toggle" id="transcript-toggle">Mostrar mais</button>
               </div>`
            : ""
        }

        ${
          scoringInProgress
            ? `<div id="scoring-stepper">
                 <span class="action-hint" id="score-running-hint"><span class="spinner"></span> Classificando os segmentos…</span>
                 ${renderFunnelProgress(segments)}
               </div>`
            : ""
        }

        ${video.selection_funnel ? renderFunnel(video.selection_funnel) : ""}
        ${video.selection_funnel ? `<div id="funnel-details"></div>` : ""}
      </div>
    </div>
  `;

  setupPlayerPoster();
  if (video.selection_funnel) loadFunnelDetails(video.id);

  if (canSegment) {
    document.getElementById("btn-segment").addEventListener("click", () => triggerSegment(video.id));
    document.getElementById("btn-score").addEventListener("click", () => triggerScore(video.id));
  }
  if (hasSegments) {
    const pipelineFinished = pendingScoring === 0 && Boolean(video.selection_funnel);
    renderSegments(segments, { showDownloads: pipelineFinished });
    watchSegmentScoring(video.id, segments);
  }

  const transcriptToggle = document.getElementById("transcript-toggle");
  if (transcriptToggle) {
    transcriptToggle.addEventListener("click", () => toggleFullTranscript(video.id));
  }
}

// Quebra o texto corrido da transcrição em frases (pela pontuação) e agrupa
// a cada poucas frases em parágrafos — o ASR devolve tudo em um bloco só,
// sem quebra nenhuma, então isso é só formatação de leitura, não muda o texto.
function formatTranscriptParagraphs(fullText) {
  const sentences = fullText.match(/[^.!?]+[.!?]+(\s+|$)/g) || [fullText];
  const paragraphs = [];
  for (let i = 0; i < sentences.length; i += 4) {
    paragraphs.push(sentences.slice(i, i + 4).join(" ").trim());
  }
  return paragraphs
    .filter((p) => p.length > 0)
    .map((p) => `<p>${escapeHtml(p)}</p>`)
    .join("");
}

async function toggleFullTranscript(videoId) {
  const box = document.getElementById("transcript-full");
  const btn = document.getElementById("transcript-toggle");
  if (!box || !btn) return;

  const isExpanded = box.classList.toggle("is-expanded");
  btn.textContent = isExpanded ? "Mostrar menos" : "Mostrar mais";

  if (!isExpanded || box.dataset.loaded === "true") return;

  box.textContent = "Carregando transcrição completa…";
  try {
    const transcript = await apiFetch(`/videos/${videoId}/transcript`);
    box.innerHTML = formatTranscriptParagraphs(transcript.full_text);
    box.dataset.loaded = "true";
  } catch (err) {
    box.textContent = `Não foi possível carregar a transcrição completa: ${err.message}`;
  }
}

// activeIndex: índice do step atual (0-based). Passe activeIndex >= steps.length - 1
// para marcar tudo como concluído (barra cheia, sem animação).
// progressWithinStep (0-1, opcional): quando o step ativo tem um sinal real de
// progresso (ex: transcrição via mlx-whisper), a barra deixa de ser
// indeterminada e reflete a fração exata dentro daquele step.
function renderStepper(steps, activeIndex, { indeterminate = true, progressWithinStep = null } = {}) {
  const lastIndex = steps.length - 1;
  const clampedIndex = Math.max(0, Math.min(activeIndex, lastIndex));
  const isDone = clampedIndex >= lastIndex;
  const hasSubProgress = !isDone && progressWithinStep !== null && Number.isFinite(progressWithinStep);
  const fillPct = isDone
    ? 100
    : hasSubProgress
      ? ((clampedIndex + progressWithinStep) / lastIndex) * 100
      : (clampedIndex / lastIndex) * 100;
  const showIndeterminate = indeterminate && !isDone && !hasSubProgress;

  return `
    <div class="stepper-wrap">
      <div class="stepper-track">
        <div class="stepper-fill ${showIndeterminate ? "is-indeterminate" : ""}" style="width:${showIndeterminate ? "" : fillPct}%"></div>
      </div>
      <div class="stepper-labels">
        ${steps
          .map((label, i) => {
            const cls = i < clampedIndex || isDone ? "is-done" : i === clampedIndex ? "is-active" : "";
            const suffix = i === clampedIndex && hasSubProgress ? ` (${Math.round(progressWithinStep * 100)}%)` : "";
            return `<span class="stepper-label ${cls}">${escapeHtml(label)}${suffix}</span>`;
          })
          .join("")}
      </div>
    </div>`;
}

const INGEST_STEPS = ["Enviado", "Preparando áudio", "Transcrevendo", "Concluído"];

function ingestStageIndex(status) {
  return { uploaded: 0, preprocessing: 1, transcribing: 2, transcribed: 3 }[status] ?? 0;
}

// Cada etapa do funil (rank.py) commita no banco em um ponto diferente —
// isso dá sinais observáveis via /segments pra saber exatamente em que
// etapa o processamento está, sem precisar que o backend exponha progresso
// explícito: basic_filters marca FILTERED_OUT; local_scoring preenche
// local_score em todo sobrevivente; diversity marca SENT_TO_CLAUDE; a
// chamada ao Claude resolve pra SELECTED/SCORING_FAILED/"not_selected_by_claude".
const FUNNEL_LIVE_STAGES = [
  { key: "basic_filters", label: "Filtros básicos" },
  { key: "local_scoring", label: "Scoring local" },
  { key: "diversity", label: "Diversidade" },
  { key: "claude", label: "Comparando com Claude" },
];

function computeFunnelStageStates(segments) {
  const anyFilteredOut = segments.some((s) => s.status === "filtered_out");
  const anyLocalScore = segments.some((s) => s.local_score !== null && s.local_score !== undefined);
  const anySentToClaude = segments.some((s) => s.status === "sent_to_claude");
  const anyClaudeResolved = segments.some(
    (s) => s.status === "selected" || s.status === "scoring_failed" || s.rejection_reason === "not_selected_by_claude"
  );

  const done = [
    anyFilteredOut || anyLocalScore || anySentToClaude || anyClaudeResolved,
    anyLocalScore || anySentToClaude || anyClaudeResolved,
    anySentToClaude || anyClaudeResolved,
    anyClaudeResolved,
  ];

  return done.map((isDone, i) => (isDone ? "done" : (i === 0 || done[i - 1]) ? "running" : "pending"));
}

function renderFunnelProgress(segments) {
  const total = segments.length;
  const states = computeFunnelStageStates(segments);
  const survivorsAfterFilters = total - segments.filter((s) => s.status === "filtered_out").length;
  const sentToClaudeCount = segments.filter((s) => s.status === "sent_to_claude" || s.claude_reason || s.status === "selected").length;

  const details = [
    states[0] !== "pending" ? `${survivorsAfterFilters} de ${total} sobreviveram` : "",
    "",
    states[2] === "done" ? `${sentToClaudeCount} enviados ao Claude` : "",
    "",
  ];

  return `
    <div class="funnel-progress">
      ${FUNNEL_LIVE_STAGES.map(
        (stage, i) => `
        <div class="funnel-progress-step is-${states[i]}">
          <div class="funnel-progress-top">
            <span class="funnel-progress-icon"></span>
            <span class="funnel-progress-label">${escapeHtml(stage.label)}</span>
            ${details[i] ? `<span class="funnel-progress-detail">${escapeHtml(details[i])}</span>` : ""}
          </div>
          <div class="funnel-progress-track">
            <div class="funnel-progress-fill ${states[i] === "running" ? "is-indeterminate" : ""}" style="width:${states[i] === "done" ? 100 : states[i] === "running" ? "" : 0}%"></div>
          </div>
        </div>`
      ).join("")}
    </div>`;
}

function renderFunnel(funnel) {
  const stages = Object.keys(FUNNEL_STAGE_LABEL).filter((key) => key in funnel);
  if (stages.length === 0) return "";

  return `
    <div class="funnel-box">
      <h3 class="section-title">Funil de seleção</h3>
      <div class="funnel-stages">
        ${stages
          .map(
            (key) => `
              <div class="funnel-stage">
                <span class="funnel-stage-count">${funnel[key]}</span>
                <span class="funnel-stage-label">${escapeHtml(FUNNEL_STAGE_LABEL[key])}</span>
              </div>`
          )
          .join('<span class="funnel-arrow"></span>')}
      </div>
    </div>`;
}

const DISCARDED_SEGMENT_STATUSES = new Set(["discarded", "filtered_out", "scoring_failed"]);

function segmentCardHtml(seg, { showDownloads = false } = {}) {
  const chips = `<div class="segment-scores">
         ${seg.local_score !== null ? `<span class="score-chip">Score local ${seg.local_score.toFixed(2)}</span>` : ""}
         ${seg.claude_score !== null ? `<span class="score-chip">Score Claude ${seg.claude_score.toFixed(1)}</span>` : ""}
         ${seg.claude_rank !== null ? `<span class="score-chip">Rank #${seg.claude_rank}</span>` : ""}
       </div>`;
  const titleHtml = seg.claude_title
    ? `<div class="segment-title">${escapeHtml(seg.claude_title)}</div>`
    : "";
  const reasonText = seg.claude_reason || null;
  const justification = reasonText
    ? `<div class="segment-justification">"${escapeHtml(reasonText)}"</div>`
    : "";
  const rejection = !reasonText && seg.rejection_reason
    ? `<div class="segment-rejection">Descartado: ${escapeHtml(seg.rejection_reason)}</div>`
    : "";
  const displayScore = seg.claude_score ?? seg.local_score;
  // querystring com os timestamps atuais só pra invalidar cache do navegador
  // quando o segmento é ajustado (nudge) — o servidor ignora esses params e
  // sempre lê start_time/end_time do banco, mas a URL muda a cada ajuste.
  const cacheBust = `?t=${seg.start_time}-${seg.end_time}`;
  const clipUrl = `/videos/${seg.video_id}/segments/${seg.id}/clip${cacheBust}`;
  const subtitleUrl = `/videos/${seg.video_id}/segments/${seg.id}/subtitle.srt${cacheBust}`;
  const downloads = showDownloads
    ? `<div class="dl-menu-wrap">
         <button type="button" class="dl-btn dl-menu-toggle" data-id="${seg.id}">Baixar</button>
         <div class="dl-menu" id="dl-menu-${seg.id}" hidden>
           ${Object.entries(RENDER_VARIANTS)
             .map(
               ([variant, v]) =>
                 `<button type="button" class="dl-render" data-id="${seg.id}" data-variant="${variant}">${escapeHtml(v.label)}</button>`
             )
             .join("")}
           <a href="${clipUrl}" download title="Corte rápido, sem legenda — para editar em outro programa">Original sem legenda (.mp4)</a>
           <a href="${subtitleUrl}" download title="Baixar a legenda .srt alinhada ao trecho">Legenda (.srt)</a>
         </div>
       </div>`
    : "";

  const nudgeRow = (field, label) => `
      <span class="nudge-label">${label}</span>
      <button class="nudge-btn" data-id="${seg.id}" data-field="${field}" data-delta="-5">−5s</button>
      <button class="nudge-btn" data-id="${seg.id}" data-field="${field}" data-delta="-1">−1s</button>
      <button class="nudge-btn" data-id="${seg.id}" data-field="${field}" data-delta="1">+1s</button>
      <button class="nudge-btn" data-id="${seg.id}" data-field="${field}" data-delta="5">+5s</button>`;

  return `
    <div class="segment-card ${seg.status === "selected" ? "is-selected" : ""}" data-id="${seg.id}">
      <div class="segment-top">
        <div class="segment-top-info">
          <span class="segment-time">${formatTime(seg.start_time)} – ${formatTime(seg.end_time)} (${Math.round(seg.end_time - seg.start_time)}s)</span>
          ${displayScore !== null && displayScore !== undefined ? `<span class="segment-score">${displayScore.toFixed(1)}</span>` : ""}
        </div>
        <div class="segment-top-actions">
          <button class="play-btn" data-id="${seg.id}">Prévia</button>
          ${downloads}
        </div>
      </div>
      ${titleHtml}
      <div class="segment-text">${escapeHtml(seg.text)}</div>
      ${chips}
      ${justification}
      ${rejection}
      <div class="render-status" id="render-status-${seg.id}">${renderStatusHtml(seg.id)}</div>
      <div class="segment-footer">
        ${badge("segment", seg.status)}
        <button class="nudge-toggle-btn ${state.expandedNudge.has(seg.id) ? "is-active" : ""}" data-id="${seg.id}">Ajustar tempo</button>
      </div>
      <div class="segment-nudge" ${state.expandedNudge.has(seg.id) ? "" : "hidden"}>
        ${nudgeRow("start_time", "Início")}
        ${nudgeRow("end_time", "Fim")}
      </div>
    </div>`;
}

function renderSegments(segments, { showDownloads = false } = {}) {
  const listEl = document.getElementById("segments-list");
  if (!listEl) return;

  const active = segments.filter((s) => !DISCARDED_SEGMENT_STATUSES.has(s.status));
  const discarded = segments.filter((s) => DISCARDED_SEGMENT_STATUSES.has(s.status));
  const cardOpts = { showDownloads };

  const activeHtml = active.length > 0
    ? active.map((s) => segmentCardHtml(s, cardOpts)).join("")
    : `<p class="empty-hint">Nenhum segmento ativo ainda.</p>`;

  const discardedHtml = discarded.length > 0
    ? `<details class="discarded-section">
         <summary>Descartados (${discarded.length})</summary>
         <div class="segments-list discarded-list">${discarded.map((s) => segmentCardHtml(s, cardOpts)).join("")}</div>
       </details>`
    : "";

  listEl.innerHTML = activeHtml + discardedHtml;
  state.segmentDownloadsVisible = showDownloads;

  attachSegmentCardListeners(listEl);
}

// Liga os listeners de um card (ou de vários, se `root` for a lista inteira).
// Isolado assim porque updateSegmentCard() precisa religar só o card que
// acabou de trocar de lugar no DOM, sem reconstruir a lista toda.
function attachSegmentCardListeners(root) {
  root.querySelectorAll(".play-btn").forEach((btn) => {
    btn.addEventListener("click", () => previewSegment(btn.dataset.id));
  });
  root.querySelectorAll(".nudge-btn").forEach((btn) => {
    btn.addEventListener("click", () =>
      nudgeSegment(btn.dataset.id, btn.dataset.field, Number(btn.dataset.delta))
    );
  });
  root.querySelectorAll(".nudge-toggle-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const segId = btn.dataset.id;
      const nudgeRow = btn.closest(".segment-card").querySelector(".segment-nudge");
      const willShow = nudgeRow.hidden;
      nudgeRow.hidden = !willShow;
      btn.classList.toggle("is-active", willShow);
      if (willShow) state.expandedNudge.add(segId);
      else state.expandedNudge.delete(segId);
    });
  });
  root.querySelectorAll(".dl-render").forEach((btn) => {
    btn.addEventListener("click", () => {
      closeAllDownloadMenus();
      requestRender(btn.dataset.id, btn.dataset.variant);
    });
  });
  root.querySelectorAll(".dl-menu-toggle").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      e.stopPropagation();
      const menu = document.getElementById(`dl-menu-${btn.dataset.id}`);
      const willShow = menu.hidden;
      closeAllDownloadMenus();
      menu.hidden = !willShow;
    });
  });
}

function closeAllDownloadMenus() {
  document.querySelectorAll(".dl-menu").forEach((menu) => {
    menu.hidden = true;
  });
}

document.addEventListener("click", (e) => {
  if (!e.target.closest(".dl-menu-wrap")) closeAllDownloadMenus();
});

// Atualiza só o card de um segmento no DOM (ex: depois de um nudge de
// tempo), em vez de reconstruir a lista inteira — evita o "flash"/pulo
// visual e preserva o estado (menus abertos, scroll) dos outros cards.
function updateSegmentCard(seg) {
  const old = document.querySelector(`.segment-card[data-id="${seg.id}"]`);
  if (!old) return;
  const wrapper = document.createElement("div");
  wrapper.innerHTML = segmentCardHtml(seg, { showDownloads: state.segmentDownloadsVisible });
  const fresh = wrapper.firstElementChild;
  old.replaceWith(fresh);
  attachSegmentCardListeners(fresh);
}

async function nudgeSegment(segmentId, field, deltaSeconds) {
  const seg = state.segments.find((s) => s.id === segmentId);
  if (!seg) return;

  const nextStart = field === "start_time" ? Math.max(0, seg.start_time + deltaSeconds) : seg.start_time;
  const nextEnd = field === "end_time" ? Math.max(0, seg.end_time + deltaSeconds) : seg.end_time;
  if (nextEnd <= nextStart) return; // ajuste inválido, ignora silenciosamente (botão nem deveria levar até aqui)

  try {
    const updated = await apiFetch(`/videos/${seg.video_id}/segments/${seg.id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ start_time: nextStart, end_time: nextEnd }),
    });
    const idx = state.segments.findIndex((s) => s.id === segmentId);
    if (idx >= 0) state.segments[idx] = { ...state.segments[idx], ...updated };
    state.expandedNudge.add(segmentId); // continua aberto — o usuário provavelmente vai clicar de novo
    updateSegmentCard(state.segments[idx]);
  } catch (err) {
    showActionError(`Não foi possível ajustar o segmento: ${err.message}`);
  }
}

function setupPlayerPoster() {
  const player = document.getElementById("player");
  if (!player) return;

  const captureFrame = () => {
    try {
      const canvas = document.createElement("canvas");
      canvas.width = player.videoWidth;
      canvas.height = player.videoHeight;
      canvas.getContext("2d").drawImage(player, 0, 0, canvas.width, canvas.height);
      player.poster = canvas.toDataURL("image/jpeg", 0.8);
    } catch (err) {
      console.warn("Não foi possível gerar a thumb do player:", err);
    }
    player.removeEventListener("seeked", captureFrame);
  };

  const onLoadedMetadata = () => {
    player.removeEventListener("loadedmetadata", onLoadedMetadata);
    player.addEventListener("seeked", captureFrame);
    // preload="metadata" não garante um frame decodificado; forçar um seek
    // é o que efetivamente baixa/decodifica o frame para capturarmos.
    player.currentTime = Math.min(1, (player.duration || 2) / 2);
  };

  if (player.readyState >= 1) {
    onLoadedMetadata();
  } else {
    player.addEventListener("loadedmetadata", onLoadedMetadata);
  }
}

function previewSegment(segmentId) {
  const player = document.getElementById("player");
  const seg = state.segments.find((s) => s.id === segmentId);
  if (!player || !seg) return;

  const onTimeUpdate = () => {
    if (player.currentTime >= seg.end_time) {
      player.pause();
      player.removeEventListener("timeupdate", onTimeUpdate);
    }
  };
  player.removeEventListener("timeupdate", player._lastPreviewHandler || (() => {}));
  player._lastPreviewHandler = onTimeUpdate;
  player.addEventListener("timeupdate", onTimeUpdate);

  player.currentTime = seg.start_time;
  player.play();
  player.scrollIntoView({ behavior: "smooth", block: "nearest" });
}

// ---------- Renderização dos cortes (jobs) ----------

function variantOfJob(job) {
  const entry = Object.entries(RENDER_VARIANTS).find(
    ([, v]) => v.body.layout === job.params.layout && v.body.subtitles === job.params.subtitles
  );
  return entry ? entry[0] : null;
}

function renderStatusHtml(segmentId) {
  const seg = state.segments.find((s) => s.id === segmentId);
  return Object.entries(RENDER_VARIANTS)
    .map(([variant, v]) => {
      const job = state.renderJobs[`${segmentId}:${variant}`];
      if (!job) return "";
      // Job de um recorte antigo (antes de um ajuste de tempo) não vale mais.
      if (seg && (job.params.start_time !== seg.start_time || job.params.end_time !== seg.end_time)) return "";
      if (job.status === "queued") {
        return `<div class="render-row"><span class="spinner"></span> ${escapeHtml(v.label)}: na fila…</div>`;
      }
      if (job.status === "running") {
        const pct = Math.round((job.progress ?? 0) * 100);
        return `<div class="render-row">
            <span>${escapeHtml(v.label)}: renderizando ${pct}%</span>
            <div class="render-track"><div class="render-fill" style="width:${pct}%"></div></div>
          </div>`;
      }
      if (job.status === "succeeded") {
        return `<div class="render-row is-done">✓ ${escapeHtml(v.label)} pronto —
            <a href="${job.download_url}" download>baixar</a></div>`;
      }
      return `<div class="render-row is-failed">Falha em ${escapeHtml(v.label)}: ${escapeHtml(job.error || "erro desconhecido")}</div>`;
    })
    .join("");
}

function refreshRenderStatus(segmentId) {
  const el = document.getElementById(`render-status-${segmentId}`);
  if (el) el.innerHTML = renderStatusHtml(segmentId);
}

function triggerDownload(url) {
  const a = document.createElement("a");
  a.href = url;
  a.download = "";
  document.body.appendChild(a);
  a.click();
  a.remove();
}

function applyJobUpdate(job) {
  if (job.type !== "render_clip" || !job.segment_id) return;
  const variant = variantOfJob(job);
  if (!variant) return;
  const key = `${job.segment_id}:${variant}`;
  const current = state.renderJobs[key];
  if (current && current.id !== job.id && current.created_at > job.created_at) return; // já temos um mais novo
  state.renderJobs[key] = job;
  if (job.status === "succeeded" && state.autoDownload.has(job.id)) {
    state.autoDownload.delete(job.id);
    triggerDownload(job.download_url);
  }
  if (job.status === "failed") state.autoDownload.delete(job.id);
  refreshRenderStatus(job.segment_id);
}

async function requestRender(segmentId, variant) {
  const seg = state.segments.find((s) => s.id === segmentId);
  if (!seg) return;
  showActionError("");
  try {
    const job = await apiFetch(`/videos/${seg.video_id}/segments/${seg.id}/renders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(RENDER_VARIANTS[variant].body),
    });
    state.autoDownload.add(job.id);
    applyJobUpdate(job);
    if (!state.sseHealthy) pollJobUntilDone(job.id);
  } catch (err) {
    showActionError(`Não foi possível iniciar a renderização: ${err.message}`);
  }
}

// Fallback quando o SSE não está conectado (ex.: proxy que bufferiza a resposta).
async function pollJobUntilDone(jobId) {
  for (;;) {
    await new Promise((r) => setTimeout(r, 2000));
    try {
      const job = await apiFetch(`/jobs/${jobId}`);
      applyJobUpdate(job);
      if (job.status === "succeeded" || job.status === "failed") return;
    } catch {
      return;
    }
  }
}

// ---------- Eventos em tempo real (SSE) ----------

function connectEvents(videoId) {
  if (state.events && state.eventsVideoId === videoId) return;
  if (state.events) state.events.close();
  if (!window.EventSource) return;

  const source = new EventSource(`/videos/${videoId}/events`);
  state.events = source;
  state.eventsVideoId = videoId;
  state.lastEventVideo = null;

  source.onopen = () => {
    state.sseHealthy = true;
  };
  source.onerror = () => {
    state.sseHealthy = false; // o navegador reconecta sozinho
  };
  source.addEventListener("deleted", () => source.close());
  source.addEventListener("snapshot", (e) => {
    const { video, jobs } = JSON.parse(e.data);
    [...jobs].reverse().forEach(applyJobUpdate); // do mais antigo pro mais novo

    const idx = state.videos.findIndex((v) => v.id === video.id);
    if (idx >= 0) state.videos[idx] = { ...state.videos[idx], ...video };
    renderVideoList();

    const prev = state.lastEventVideo;
    state.lastEventVideo = video;
    if (video.id !== state.selectedId || prev === null) return;
    const changed =
      prev.status !== video.status ||
      (video.status === "transcribing" && prev.transcription_progress !== video.transcription_progress);
    if (changed) {
      apiFetch(`/videos/${video.id}`).then((detail) => renderDetail(detail)).catch(() => {});
    }
  });
}

// ---------- "Como os cortes foram escolhidos" ----------

function formatDuration(ms) {
  if (ms === null || ms === undefined) return "—";
  const s = ms / 1000;
  if (s < 1) return `${Math.round(ms)} ms`;
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  return `${m} min ${Math.round(s % 60)} s`;
}

function barList(rows, { format = (v) => v } = {}) {
  const max = Math.max(...rows.map((r) => r.value), 0) || 1;
  return `<div class="bar-list">
    ${rows
      .map(
        (r) => `<div class="bar-row">
          <span class="bar-label">${escapeHtml(r.label)}</span>
          <div class="bar-track"><div class="bar-fill" style="width:${(r.value / max) * 100}%"></div></div>
          <span class="bar-value">${escapeHtml(format(r.value))}</span>
        </div>`
      )
      .join("")}
  </div>`;
}

function renderFunnelDetails(data) {
  const parts = [];
  const steps = data.metrics?.steps || {};
  const stepRows = Object.entries(steps)
    .filter(([, ms]) => ms !== null)
    .map(([key, ms]) => ({ label: STEP_LABEL[key] || key, value: ms }));
  const llm = data.metrics?.llm;

  if (stepRows.length > 0) {
    const totalMs = stepRows.reduce((acc, r) => acc + r.value, 0);
    const ratio = data.duration_seconds ? (data.duration_seconds * 1000) / totalMs : null;
    parts.push(`
      <div class="insight">
        <h4>Tempo de processamento</h4>
        <p class="insight-headline">
          ${data.duration_seconds ? `${formatTime(data.duration_seconds)} de vídeo processados em ` : ""}<strong>${formatDuration(totalMs)}</strong>
          ${ratio && ratio > 1 ? `<span class="insight-sub">(${ratio.toFixed(1)}× mais rápido que o tempo real)</span>` : ""}
        </p>
        ${barList(stepRows, { format: formatDuration })}
      </div>`);
  }

  if (llm) {
    const cost = llm.cost_usd !== null && llm.cost_usd !== undefined ? `US$ ${Number(llm.cost_usd).toFixed(4)}` : "—";
    const tokens = llm.input_tokens ? `${llm.input_tokens.toLocaleString("pt-BR")} → ${(llm.output_tokens ?? 0).toLocaleString("pt-BR")} tokens` : "";
    parts.push(`
      <div class="insight">
        <h4>Decisão final (Claude)</h4>
        <p class="insight-headline"><strong>1 chamada</strong> comparando ${data.funnel?.sentToClaude ?? "?"} candidatos · custo ${escapeHtml(cost)}</p>
        <p class="insight-sub">${escapeHtml(llm.model || "")} via ${llm.backend === "api" ? "API" : "Claude Code CLI"}${tokens ? ` · ${escapeHtml(tokens)}` : ""}</p>
      </div>`);
  }

  const reasonRows = Object.entries(data.rejection_reasons || {}).map(([key, count]) => ({
    label: REJECTION_REASON_LABEL[key] || key,
    value: count,
  }));
  if (reasonRows.length > 0) {
    parts.push(`<div class="insight"><h4>Por que os outros trechos saíram</h4>${barList(reasonRows)}</div>`);
  }

  if ((data.selected || []).length > 0) {
    parts.push(`
      <div class="insight">
        <h4>${data.selected.length === 1 ? "O corte escolhido" : `Os ${data.selected.length} cortes escolhidos`}</h4>
        ${data.selected
          .map((s) => {
            const breakdown = Object.entries(s.local_score_breakdown || {})
              .filter(([k]) => k in BREAKDOWN_LABEL)
              .map(([k, v]) => ({ label: BREAKDOWN_LABEL[k], value: Number(v) || 0 }));
            return `<details class="pick">
              <summary><span class="pick-rank">#${s.claude_rank ?? "?"}</span> ${escapeHtml(s.claude_title || formatTime(s.start_time))}
                <span class="pick-time">${formatTime(s.start_time)}–${formatTime(s.end_time)}</span></summary>
              ${s.claude_reason ? `<p class="segment-justification">"${escapeHtml(s.claude_reason)}"</p>` : ""}
              ${breakdown.length ? barList(breakdown, { format: (v) => v.toFixed(2) }) : ""}
            </details>`;
          })
          .join("")}
      </div>`);
  }

  return parts.length
    ? `<details class="funnel-details" open><summary>Como os cortes foram escolhidos</summary>${parts.join("")}</details>`
    : "";
}

async function loadFunnelDetails(videoId) {
  const el = document.getElementById("funnel-details");
  if (!el) return;
  try {
    const data = await apiFetch(`/videos/${videoId}/funnel`);
    if (videoId === state.selectedId) el.innerHTML = renderFunnelDetails(data);
  } catch (err) {
    console.warn("Não foi possível carregar o detalhe do funil", err);
  }
}

// ---------- Ações ----------

function showActionError(message) {
  const el = document.getElementById("action-error");
  if (!el) return;
  el.innerHTML = message ? `<div class="error-banner">${escapeHtml(message)}</div>` : "";
}

async function triggerSegment(videoId) {
  const btn = document.getElementById("btn-segment");
  if (btn) btn.disabled = true;
  showActionError("");
  try {
    await apiFetch(`/videos/${videoId}/segment`, { method: "POST" });
    const video = await apiFetch(`/videos/${videoId}`);
    await renderDetail(video);
  } catch (err) {
    showActionError(err.message);
    if (btn) btn.disabled = false;
  }
}

async function triggerScore(videoId) {
  const btn = document.getElementById("btn-score");
  if (btn) {
    btn.disabled = true;
    btn.textContent = "Pontuando…";
  }
  showActionError("");

  // Mostra a barra de progresso na hora do clique, sem esperar a resposta do
  // servidor — a chamada POST só confirma que a task foi aceita em
  // background, então esperar por ela pra exibir o painel deixaria o clique
  // com sensação de "não fez nada" por um instante.
  state.scoringTriggered.add(videoId);
  let stepperWrap = document.getElementById("scoring-stepper");
  if (!stepperWrap) {
    stepperWrap = document.createElement("div");
    stepperWrap.id = "scoring-stepper";
    document.querySelector(".detail-right")?.insertAdjacentElement("afterbegin", stepperWrap);
  }
  stepperWrap.innerHTML = `
    <span class="action-hint" id="score-running-hint"><span class="spinner"></span> Classificando os segmentos…</span>
    ${renderFunnelProgress(state.segments)}`;

  try {
    await apiFetch(`/videos/${videoId}/score`, { method: "POST" });
    // A classificação roda em background no servidor — o servidor já
    // respondeu "aceito", não "terminou". renderDetail vai mostrar o stepper
    // de progresso (que se auto-atualiza via watchSegmentScoring) em vez de
    // reabilitar o botão aqui.
    const video = await apiFetch(`/videos/${videoId}`);
    await renderDetail(video);
  } catch (err) {
    state.scoringTriggered.delete(videoId);
    showActionError(err.message);
    if (btn) {
      btn.disabled = false;
      btn.textContent = "2. Pontuar segmentos";
    }
    document.getElementById("score-running-hint")?.remove();
    document.getElementById("scoring-stepper")?.remove();
  }
}

function updateScoringProgress(segments) {
  const wrap = document.getElementById("scoring-stepper");
  if (!wrap) return;
  wrap.innerHTML = renderFunnelProgress(segments);
}

function watchSegmentScoring(videoId, segments) {
  const key = `segments:${videoId}`;

  if (!isScoringInProgress(videoId, segments)) {
    if (state.pollTimers[key]) {
      clearInterval(state.pollTimers[key]);
      delete state.pollTimers[key];
    }
    return;
  }
  if (state.pollTimers[key]) return; // já está sondando

  state.pollTimers[key] = setInterval(async () => {
    try {
      const fresh = await apiFetch(`/videos/${videoId}/segments`);
      if (videoId === state.selectedId) {
        state.segments = fresh;
        renderSegments(fresh);
        updateScoringProgress(fresh);
      }
      if (!fresh.some((s) => s.status === "pending_scoring")) {
        clearInterval(state.pollTimers[key]);
        delete state.pollTimers[key];
        if (videoId === state.selectedId) {
          const video = await apiFetch(`/videos/${videoId}`);
          await renderDetail(video);
        }
      }
    } catch (err) {
      console.error("Erro ao sondar segmentos", err);
    }
  }, 3000);
}

// ---------- Escolher vídeo (Finder nativo, sem copiar pro projeto) ----------

async function pickVideo() {
  pickBtn.disabled = true;
  pickLabel.textContent = "Abrindo o Finder…";
  try {
    const result = await apiFetch("/videos/pick", { method: "POST" });
    if (result && result.canceled) {
      return; // usuário fechou o seletor sem escolher nada
    }
    const video = result;
    state.videos.unshift(video);
    state.selectedId = video.id;
    renderVideoList();
    await renderDetail(video);
    ensurePollingForVideos(state.videos);
  } catch (err) {
    alert(`Não foi possível abrir o vídeo: ${err.message}`);
  } finally {
    pickBtn.disabled = false;
    pickLabel.textContent = "Escolher vídeo no Finder…";
  }
}

// ---------- Upload pelo navegador (Windows/Linux/Docker, sem Finder) ----------

const uploadInput = document.createElement("input");
uploadInput.type = "file";
uploadInput.accept = ".mp4,.mov,video/mp4,video/quicktime";
uploadInput.hidden = true;
document.body.appendChild(uploadInput);

function uploadVideo(file) {
  pickBtn.disabled = true;
  const xhr = new XMLHttpRequest();
  xhr.open("POST", `${API}/videos`);
  xhr.upload.onprogress = (e) => {
    if (e.lengthComputable) pickLabel.textContent = `Enviando… ${Math.round((e.loaded / e.total) * 100)}%`;
  };
  xhr.onload = async () => {
    pickBtn.disabled = false;
    pickLabel.textContent = "Enviar vídeo…";
    let body = null;
    try {
      body = JSON.parse(xhr.responseText);
    } catch {
      /* corpo vazio */
    }
    if (xhr.status !== 201) {
      alert(`Não foi possível enviar o vídeo: ${body?.detail || xhr.statusText}`);
      return;
    }
    state.videos.unshift(body);
    await selectVideo(body.id);
    ensurePollingForVideos(state.videos);
  };
  xhr.onerror = () => {
    pickBtn.disabled = false;
    pickLabel.textContent = "Enviar vídeo…";
    alert("Falha de rede ao enviar o vídeo");
  };
  const form = new FormData();
  form.append("file", file);
  xhr.send(form);
}

uploadInput.addEventListener("change", () => {
  if (uploadInput.files.length > 0) uploadVideo(uploadInput.files[0]);
  uploadInput.value = "";
});

pickBtn.addEventListener("click", () => {
  if (state.system.native_picker) pickVideo();
  else uploadInput.click();
});

// ---------- Boot ----------

apiFetch("/system")
  .then((system) => {
    state.system = system;
    if (!system.native_picker) {
      pickLabel.textContent = "Enviar vídeo…";
      const hint = document.querySelector(".pick-hint");
      if (hint) hint.textContent = "Envie um .mp4 ou .mov do culto — o arquivo é copiado para a pasta do app.";
    }
  })
  .catch(() => {});

loadVideos();
