<p align="center"><img src="frontend/public/favicon.svg" width="64" alt="Kairos"></p>

# Kairos

![CI](https://github.com/OWNER/kairos/actions/workflows/ci.yml/badge.svg)

> *Kairos* (grego): o momento certo.

**Transforma a gravação de um culto (1h30 de vídeo) em cortes verticais prontos para Reels/Shorts**, com a live no centro sobre um fundo desfocado e legenda palavra a palavra — escolhidos por um funil que só chama o LLM no final.

<!-- Coloque aqui um GIF curto (≤ 15 s): escolher vídeo → funil → baixar o Reels. -->
<!-- ![demo](demo.gif) -->

## Como funciona

```mermaid
flowchart LR
    V[🎥 Vídeo do culto] --> A[ffmpeg<br/>extrai áudio]
    A --> W[Whisper<br/>timestamps por palavra]
    W --> S[Segmentação<br/>~300 janelas de 45–75 s]
    S --> F1[Filtros básicos<br/>duração, fala, saudações]
    F1 -->|~150| F2[Score local<br/>8 heurísticas + energia do áudio]
    F2 -->|~60| F3[Diversidade<br/>embeddings + MMR]
    F3 -->|~30| C[Claude<br/>1 chamada comparativa]
    C -->|5| R[Render 9:16<br/>fundo desfocado + legenda]
```

A ideia central é **gastar LLM só onde ele faz diferença**: as etapas baratas e locais (filtros, heurísticas, embeddings) reduzem 300 candidatos para 30, e o Claude recebe todos de uma vez para **comparar** e escolher os 5 melhores com título e justificativa. Antes eram ~300 chamadas individuais; hoje é **uma**.

Cada segmento descartado guarda o motivo (`rejection_reason`), e o app mostra na tela por que os outros trechos saíram, quanto tempo cada etapa levou e quanto custou a chamada ao Claude.

## Destaques técnicos

| | |
|---|---|
| **Corte vertical 9:16** | Por padrão, a imagem da live inteira (16:9) no centro, sobre ela mesma ampliada, desfocada e escurecida — o desfoque é feito em 1/8 da resolução, barato por frame. Legenda em Poppins com um retângulo azul atrás da palavra falada. Alternativa (`VERTICAL_STYLE=face_crop`): detecção de rosto (YuNet/OpenCV) amostrada a 2 fps → trilha suavizada com filtro de mediana + "câmera virtual" com zona morta e EMA (sem tremer). Legenda palavra a palavra (e, opcional, `TITLE_ENABLED=true`, uma cartela com o título do Claude) desenhadas em Python (Pillow) e enviados ao ffmpeg por pipe — funciona com qualquer build do ffmpeg, inclusive os sem `libass`. |
| **Fila de jobs persistente** | SQLite, sem Redis: reserva atômica (`UPDATE … RETURNING`), filas separadas para pipeline pesado e render, retry, deduplicação e recuperação de jobs interrompidos quando o app reinicia. |
| **Tempo real** | Server-Sent Events com status, progresso da transcrição e do render (com fallback para polling). |
| **Ranking plugável** | `RANKER_BACKEND=cli` usa a CLI do Claude Code (login da assinatura, sem crédito de API); `api` usa o SDK `anthropic` com saída estruturada (JSON Schema) — mesmo prompt, schema e validação. |
| **Transcrição por plataforma** | `mlx-whisper` (Metal) no Apple Silicon, `faster-whisper` (CPU/CUDA) no resto — escolhido pelo `requirements.txt`. |
| **Avaliação** | `scripts/evaluate_ranking.py` compara os cortes do app com os escolhidos por uma pessoa (precision@k, recall e IoU temporal). |
| **Frontend** | React 19 + TypeScript + Vite + Tailwind 4, com TanStack Query alimentado por SSE (o servidor escreve direto no cache). Prévia vertical dos cortes, mapa da pregação, funil e estúdio de ajuste/exportação. |
| **Upload de GBs** | O arquivo vai cru no corpo da requisição e é gravado em disco enquanto chega — sem multipart, que obrigava o servidor a decodificar tudo de novo depois do envio. |

## Decisões e aprendizados

Testes com cultos reais que mudaram o projeto:

- **Whisper 4-bit entrou em loop de repetição** (ficou repetindo a mesma palavra pelo resto do áudio). O padrão é o `large-v3-turbo` 8-bit: mesmo encoder do large-v3, cabe em 8 GB de RAM e é estável.
- **Pré-processar o áudio piorou a transcrição.** Denoise + filtros + loudnorm fizeram o mesmo trecho cair de 575 palavras coerentes para 470 terminando em "– – – – E aí". A etapa existe, mas vem desligada.
- **Comparar em vez de pontuar um por um.** A primeira versão fazia uma chamada `claude -p` por segmento (até ~300 por culto). Hoje o funil local reduz para ~30 e o Claude compara todos numa única chamada, devolvendo o top 5 já ordenado.
- **Diversidade antes do LLM.** Janelas deslizantes geram muitos trechos parecidos; a etapa de embeddings + MMR evita gastar as vagas do Claude com variações da mesma ideia.
<!-- TODO: acrescente aqui o que você observou nos testes com cultos reais (antes/depois de cada etapa). -->


## Arquitetura

```
navegador ──> web (React; nginx no Docker, Vite em dev) ──/api/*──> api (FastAPI)
                                                                     ├── fila de jobs + worker (threads)
                                                                     ├── SQLite (Alembic)
                                                                     └── disco: vídeos, áudio, cortes
```

A API não serve HTML: o front fala sempre com `/api/*`, e quem repassa para o FastAPI é o Vite (dev) ou o nginx (Docker).

## Rodando

Requisitos: Python 3.11+, Node 20+, `ffmpeg` no PATH e, para o ranking, a [CLI do Claude Code](https://docs.claude.com/claude-code) logada (padrão) **ou** uma `ANTHROPIC_API_KEY` com `RANKER_BACKEND=api`.

```bash
# API — terminal 1
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                  # opcional: modelos, backend do ranking, visual da legenda
uvicorn app.main:app --reload

# Frontend — terminal 2
cd frontend && npm install && npm run dev
```

Abra http://localhost:5173. As migrations do banco (SQLite, no diretório de dados do usuário) rodam sozinhas na subida da API; a documentação da API fica em http://127.0.0.1:8000/docs.

### Docker

```bash
ANTHROPIC_API_KEY=sk-ant-... docker compose up --build
```

Abra http://localhost:8080. No container a transcrição roda em CPU (`faster-whisper`), o ranking usa a API e o vídeo entra pelo upload do navegador. Banco, cortes e o cache do modelo do Whisper (baixado na primeira transcrição, ~1,6 GB) ficam no volume `kairos-data`.

## Desenvolvimento

```bash
pytest                                 # API: funil, legenda, reenquadramento, fila, upload e migrations
ruff check . && ruff format --check .
cd frontend && npm run typecheck && npm test
```

Avaliar o ranking contra uma escolha humana:

```bash
cp scripts/ground_truth.example.json ground_truth.json   # preencha com vídeos e cortes reais
python scripts/evaluate_ranking.py ground_truth.json
```

## Estrutura

```
app/
  api/          rotas finas (vídeos, jobs, eventos SSE)
  services/     regras de negócio
  jobs/         fila persistente, worker e handlers
  pipeline/     ingestão, transcrição, segmentação, funil, ranking, render 9:16
  models/ schemas/   SQLAlchemy + Pydantic
  assets/       prompt do ranking, fonte (OFL) e modelo de rosto YuNet (MIT)
frontend/       React + TypeScript (Vite), nginx.conf e Dockerfile próprios
alembic/        migrations
scripts/        avaliação do ranking
tests/
```

## Licença

MIT — ver [LICENSE](LICENSE). Fonte e modelo de terceiros listados em [app/assets/NOTICE.md](app/assets/NOTICE.md).
