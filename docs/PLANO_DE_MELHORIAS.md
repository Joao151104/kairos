# Plano de melhorias — Betesda Clips

Objetivo: deixar o projeto pronto para ser mostrado publicamente (GitHub + post no LinkedIn),
priorizando **impacto visual** primeiro e **robustez de engenharia** depois.

Cada fase termina num estado "postável" — dá para parar em qualquer uma e publicar.

## Status (03/12/2026)

| Fase | Status | Observações |
|---|---|---|
| 0 | ✅ feito | |
| 1 | ✅ feito | Rosto via YuNet/OpenCV (não MediaPipe: pesado demais para o PyInstaller). Legenda/título desenhados em Python porque o ffmpeg do Homebrew não tem libass/drawtext. |
| 2 | ✅ feito | |
| 3 | ✅ feito | 3.1 (fila) foi adiantado para a Fase 1, já que o render precisa de job com progresso. |
| 4 | ✅ feito | Dockerfile **não testado** (daemon do Docker estava parado). CI roda no primeiro push ao GitHub. |
| 5 | ⏭️ pulado | Opcional; frontend continua em JS puro. |
| 6 | 🟡 parcial | README reescrito. Faltam: GIF/vídeo de demo e os números reais (rodar um culto completo). |

---

## Fase 0 — Repositório apresentável (≈ 0,5 dia)

| # | Tarefa | Arquivos | Pronto quando |
|---|---|---|---|
| 0.1 | Ampliar `.gitignore`: `dist/`, `build/`, `.venv*/`, `.pytest_cache/`, `.DS_Store`, `*.spec` gerados, `storage/validation/` | `.gitignore` | `git status` só mostra código-fonte |
| 0.2 | `git init` + primeiro commit limpo; conferir que `.env` **não** entra | — | `git ls-files` sem `.env`, áudios ou binários |
| 0.3 | Adicionar `ruff` (lint + format) e `pyproject.toml` com config do ruff e do pytest | `pyproject.toml`, `requirements-dev.txt` | `ruff check .` e `pytest` passam |
| 0.4 | Separar dependências: `requirements.txt` (runtime) e `requirements-dev.txt` (pytest, ruff, httpx) | `requirements*.txt` | instalação de produção não traz pytest |
| 0.5 | Corrigir README: hoje pede `ANTHROPIC_API_KEY`, mas o ranking usa o login da CLI `claude` | `README.md` | Setup descrito bate com o código |
| 0.6 | Adicionar `LICENSE` (MIT) | `LICENSE` | — |

---

## Fase 1 — Corte pronto para Reels/Shorts (≈ 3–4 dias) ⭐ maior impacto

Hoje `/clip` exporta o trecho no formato original + `.srt` separado. Meta: **um MP4 vertical pronto para postar**.

| # | Tarefa | Arquivos | Pronto quando |
|---|---|---|---|
| 1.1 | Gerador de legenda `.ass` estilizada, palavra-a-palavra (palavra atual destacada), reaproveitando `words_in_range` | `app/pipeline/subtitles.py` (novo) | Teste unitário valida tempos e estilos |
| 1.2 | Detecção de rosto amostrada (ex.: 2 fps) com **MediaPipe Face Detection** → trilha de centro X suavizada (média móvel / EMA) | `app/pipeline/reframe.py` (novo) | Função pura `smooth_track()` testada; fallback = crop central se não achar rosto |
| 1.3 | Render 9:16 (1080×1920) via ffmpeg: crop dinâmico (`crop` com expressão ou `sendcmd`) + `subtitles=` queimando o `.ass` + título do Claude nos 3 s iniciais (`drawtext`) | `app/pipeline/clip_export.py` | Clipe abre no celular com legenda e enquadramento corretos |
| 1.4 | Parâmetro de formato no endpoint: `GET /videos/{id}/segments/{sid}/clip?format=original\|vertical&subtitles=burned\|none` | `app/api/videos.py` | Formato antigo continua funcionando (compatível) |
| 1.5 | Render é lento → executar como job (ver Fase 3) ou, nesta fase, cachear o arquivo gerado em `storage/clips/` com chave `(segment_id, start, end, format)` | `app/config.py`, `clip_export.py` | Segundo download é instantâneo |
| 1.6 | Botões no front: "Baixar Reels (9:16)" e "Baixar original" + preview vertical | `frontend/app.js`, `style.css` | — |
| 1.7 | Configurações: fonte, cor de destaque, posição da legenda, logo opcional (há logos em `frontend/assets/`) | `app/config.py` | Trocável via `.env` |

Dependência nova: `mediapipe` (+ `opencv-python-headless` para ler frames).

---

## Fase 2 — Funil visível + métricas (≈ 2 dias)

O diferencial técnico do projeto (300 → 150 → 60 → 30 → 5) hoje fica escondido no banco.

| # | Tarefa | Arquivos | Pronto quando |
|---|---|---|---|
| 2.1 | Persistir tempo de cada etapa: estender `log_duration` para devolver a duração e gravar em `video.pipeline_metrics` (JSON) — ingest, transcrição, segmentação, filtros, scoring, diversidade, Claude | `app/logging_config.py`, `app/models/video.py`, migration Alembic | `GET /videos/{id}` retorna as durações |
| 2.2 | Capturar uso de tokens e custo da chamada ao Claude (a saída `--output-format json` da CLI traz `usage` / `total_cost_usd`) | `app/pipeline/claude_ranking.py` | Custo por vídeo salvo em `pipeline_metrics` |
| 2.3 | Endpoint `GET /videos/{id}/funnel`: contagens por etapa + histograma de `rejection_reason` | `app/api/videos.py`, `app/schemas/` | — |
| 2.4 | Tela "Como os cortes foram escolhidos": gráfico de funil, motivos de descarte, e para cada um dos 5 finais o `local_score_breakdown` + justificativa do Claude | `frontend/` | Print dessa tela entra no README/post |
| 2.5 | Seção "Números" no README: tempo total para 1h30 de culto, custo, hardware | `README.md` | — |

---

## Fase 3 — Robustez de backend (≈ 3–4 dias)

| # | Tarefa | Arquivos | Pronto quando |
|---|---|---|---|
| 3.1 | **Fila de jobs persistente** em SQLite: tabela `jobs` (id, type, video_id, status, attempts, error, timestamps) + worker em thread que consome com `UPDATE ... RETURNING` atômico. Substitui `BackgroundTasks` | `app/jobs/` (novo), `app/main.py` (lifespan inicia o worker), migration | Matar o processo no meio da transcrição e reiniciar → job é retomado/re-tentado |
| 3.2 | Jobs cobrem: ingest+transcrição, scoring, render de clipe vertical | `app/api/videos.py` | Endpoints só enfileiram e retornam `202` + `job_id` |
| 3.3 | **SSE** `GET /videos/{id}/events` emitindo status/progresso; front troca `setInterval` por `EventSource` (manter polling como fallback) | `app/api/events.py` (novo), `frontend/app.js` | Barra de progresso atualiza em tempo real |
| 3.4 | **Abstração `Ranker`** (Protocol): `ClaudeCliRanker` (atual — usa assinatura Pro/Max, sem custo de API) e `AnthropicApiRanker` (SDK `anthropic` com structured output). Escolha via `RANKER_BACKEND=cli\|api` | `app/pipeline/ranking/` | Ambos passam no mesmo teste com resposta mockada; permite rodar em servidor/Docker sem a CLI |
| 3.5 | Camada `services/`: tirar regra de negócio de `app/api/videos.py` (363 linhas) — rotas só validam, chamam serviço e serializam | `app/services/video_service.py` | Rotas com < 15 linhas cada |
| 3.6 | Tratar `/videos/pick` fora do macOS: retornar `501` com mensagem clara e esconder o botão no front | `app/api/videos.py`, `frontend/app.js` | — |

---

## Fase 4 — Qualidade e distribuição (≈ 2–3 dias)

| # | Tarefa | Arquivos | Pronto quando |
|---|---|---|---|
| 4.1 | Testes de API com `TestClient` + SQLite em memória (upload, listagem, patch de tempo, 404s) | `tests/api/` | Cobertura das rotas principais |
| 4.2 | Testes dos novos módulos puros (`subtitles`, `smooth_track`, fila de jobs) | `tests/` | — |
| 4.3 | **GitHub Actions**: ruff + pytest em Ubuntu (faster-whisper) com cache de pip; badge no README | `.github/workflows/ci.yml` | CI verde |
| 4.4 | **Dockerfile** (Python slim + ffmpeg, backend `faster-whisper` CPU, `RANKER_BACKEND=api`) + `docker-compose.yml` com volume para dados | `Dockerfile`, `docker-compose.yml` | `docker compose up` e abrir `localhost:8000` |
| 4.5 | **Avaliação do ranking**: 2–3 cultos com cortes escolhidos manualmente → script que mede quantos do Top 5 batem (precision@5 / sobreposição temporal). Útil para calibrar os pesos do `local_scoring` | `scripts/evaluate_ranking.py`, `eval/` | Número citável no README ("X de 5 cortes coincidem com a escolha da equipe de mídia") |

---

## Fase 5 — Frontend moderno (opcional, ≈ 4–5 dias)

Só se sobrar tempo — não é necessário para o post.

| # | Tarefa | Pronto quando |
|---|---|---|
| 5.1 | Migrar `frontend/` para React + Vite + TypeScript + Tailwind; build gera `frontend/dist`, servido pelo FastAPI como hoje | Mesmas funcionalidades |
| 5.2 | Timeline com waveform (wavesurfer.js) para ajustar início/fim arrastando | — |
| 5.3 | Galeria com os 5 cortes em preview 9:16 lado a lado | — |
| 5.4 | Ajustar scripts do PyInstaller para incluir `frontend/dist` | Executável continua funcionando |

---

## Fase 6 — Material do post

1. GIF curto (≤ 15 s) no topo do README: upload → funil → cortes.
2. Vídeo do post (30–45 s): "1h30 de culto → 5 Reels prontos", mostrando um corte vertical final.
3. Diagrama do funil em Mermaid no README.
4. Seção "Decisões e aprendizados" com casos reais já documentados no código:
   - Whisper 4-bit entrou em loop de repetição → ficou o 8-bit;
   - pré-processamento de áudio (denoise/loudnorm) **piorou** a transcrição;
   - trocar ~300 chamadas individuais ao LLM por **uma** chamada comparativa com candidatos pré-filtrados.
5. Texto do post: problema (equipe de mídia gasta horas cortando culto) → solução → números da Fase 2 → link do repo.

---

## Ordem e esforço

| Fase | Esforço | Postável ao final? |
|---|---|---|
| 0 — Repo apresentável | 0,5 dia | — |
| 1 — Reels 9:16 com legenda | 3–4 dias | ✅ já dá para postar |
| 2 — Funil + métricas | 2 dias | ✅ post mais forte |
| 3 — Robustez de backend | 3–4 dias | |
| 4 — Testes, CI, Docker, avaliação | 2–3 dias | ✅ versão "engenharia" |
| 5 — Frontend React | 4–5 dias | opcional |

**O que não mudar:** linguagem (Python é a escolha certa para Whisper/embeddings/ffmpeg), FastAPI, SQLite como padrão,
SQLAlchemy + Alembic (Prisma foi avaliado e descartado: client Python sem manutenção e dependência de Node/engine no executável)
e o uso da CLI `claude` como backend padrão (ela usa a assinatura em vez de crédito de API — a Fase 3.4 só adiciona a alternativa).
