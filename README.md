<p align="center"><img src="frontend/public/favicon.svg" width="64" alt="Kairos"></p>

<h1 align="center">Kairos</h1>

<p align="center">
  Transforma a gravação de um culto em cortes verticais prontos para Reels e Shorts.<br>
  <img src="https://github.com/Joao151104/kairos/actions/workflows/ci.yml/badge.svg" alt="CI">
</p>

> *Kairos* (grego): o momento certo.

Você envia o vídeo do culto (1h30, por exemplo). O Kairos transcreve a pregação, encontra os **5 melhores trechos** e exporta cada um em **9:16**, com a live no centro, fundo desfocado e legenda palavra a palavra.

<!-- Coloque aqui um GIF curto (≤ 15 s): escolher vídeo → funil → baixar o Reels. -->

---

## Sumário

1. [Começando](#começando)
2. [Como usar](#como-usar)
3. [Configuração](#configuração)
4. [Como funciona](#como-funciona)
5. [Desenvolvimento](#desenvolvimento)
6. [Decisões e aprendizados](#decisões-e-aprendizados)

---

## Começando

Escolha **uma** das duas formas.

### Opção A — No Mac (recomendado)

Usa a GPU do Apple Silicon para transcrever, bem mais rápido que o Docker.

**Precisa de:** Python 3.11+, Node 20+, `ffmpeg` (`brew install ffmpeg`) e a [CLI do Claude Code](https://docs.claude.com/claude-code) logada.

```bash
# 1. API (terminal 1)
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload

# 2. Frontend (terminal 2)
cd frontend && npm install && npm run dev
```

Abra **http://localhost:5173**.

### Opção B — Docker

Para servidor (Oracle, VPS) ou para quem não quer instalar nada. A transcrição roda no CPU, então é mais lenta.

**Precisa de:** Docker e uma chave da API da Anthropic.

```bash
ANTHROPIC_API_KEY=sk-ant-... docker compose up --build
```

Abra **http://localhost:8080**.

> Na primeira transcrição o modelo do Whisper (~1,6 GB) é baixado; isso pode demorar alguns minutos.
> Banco, vídeos, cortes e o modelo ficam no volume `kairos-data`.

---

## Como usar

1. **Envie o vídeo** do culto pela tela inicial.
2. **Aguarde o processamento**: extração do áudio → transcrição → seleção dos trechos. O progresso aparece em tempo real.
3. **Veja os 5 cortes** escolhidos, cada um com título e o motivo da escolha. Dá para ver também por que os outros trechos ficaram de fora.
4. **Clique em Gerar** no corte que quiser e baixe o Reels quando terminar.

---

## Configuração

Tudo é opcional: sem `.env`, o Kairos usa os padrões. O [.env.example](.env.example) lista todas as opções comentadas.

### Seleção dos cortes (Claude)

| Variável | Padrão | O que faz |
|---|---|---|
| `RANKER_BACKEND` | `cli` | `cli` usa a CLI do Claude Code logada (sem crédito de API). `api` usa a `ANTHROPIC_API_KEY` — necessário no Docker/servidor. |
| `ANTHROPIC_MODEL` | `claude-sonnet-4-6` | Modelo que compara e escolhe os cortes. |

### Transcrição

| Variável | Padrão | O que faz |
|---|---|---|
| `WHISPER_MODEL` | `mlx-community/whisper-large-v3-turbo-8bit` | Modelo usado no Mac (Apple Silicon). |
| `WHISPER_MODEL_FASTER_WHISPER` | `large-v3-turbo` | Modelo usado no Linux/Docker. |

### Visual do corte

| Variável | Padrão | O que faz |
|---|---|---|
| `FOREGROUND_SCALE` | `1.25` | Tamanho da live. `1.0` = imagem 16:9 inteira; acima disso corta as laterais. |
| `BACKGROUND_BLUR` | `0.02` | Intensidade do desfoque do fundo. |
| `BACKGROUND_OPACITY` | `0.45` | Brilho do fundo (`0` = preto, `1` = original). |
| `VERTICAL_STYLE` | `blur_background` | `face_crop` troca o fundo desfocado por um recorte 9:16 que segue o rosto do pregador. |

### Legenda

| Variável | Padrão | O que faz |
|---|---|---|
| `CAPTION_FONT_SCALE` | `0.06` | Tamanho da fonte (fração da largura do vídeo). |
| `CAPTION_MAX_LINES` | `2` | Máximo de linhas; se não couber, a fonte diminui só naquele trecho. |
| `CAPTION_MAX_WORDS` | `4` | Palavras por bloco na tela. |
| `CAPTION_POSITION` | `0.775` | Altura da legenda (fração da altura do vídeo). |
| `CAPTION_HIGHLIGHT_COLOR` | `#38BDF8` | Cor do retângulo atrás da palavra falada. |
| `CAPTION_STROKE_SCALE` | `0.045` | Espessura do contorno das letras (`0` = sem contorno). |
| `TITLE_ENABLED` | `false` | Mostra o título do Claude nos primeiros segundos do corte. |

---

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

**A ideia central:** as etapas locais e baratas (filtros, heurísticas, embeddings) reduzem ~300 candidatos para 30. Só então o Claude entra, recebendo todos de uma vez para **comparar** e escolher os 5 melhores. É **uma** chamada por culto, em vez de uma por trecho.

Cada trecho descartado guarda o motivo, e o app mostra isso na tela junto com o tempo de cada etapa e o custo da chamada ao Claude.

### Arquitetura

```
navegador ──> web (React) ──/api/*──> api (FastAPI)
                                       ├── fila de jobs + worker
                                       ├── SQLite (Alembic)
                                       └── disco: vídeos, áudio, cortes
```

O front sempre chama `/api/*`; quem repassa para o FastAPI é o Vite (em dev) ou o nginx (no Docker).

<details>
<summary><b>Detalhes técnicos</b></summary>

- **Render 9:16:** o ffmpeg só decodifica e codifica; a composição (fundo desfocado, legenda, logo) é feita em Python com OpenCV + Pillow. Funciona com qualquer build do ffmpeg, inclusive sem `libass`. O desfoque é calculado em 1/8 da resolução, barato por frame.
- **Modo `face_crop`:** detecção de rosto (YuNet) a 2 fps, trilha suavizada com mediana e "câmera virtual" com zona morta + EMA, para não tremer.
- **Fila de jobs persistente:** no próprio SQLite, sem Redis. Reserva atômica (`UPDATE … RETURNING`), filas separadas para processamento e render, retry, deduplicação e recuperação de jobs interrompidos.
- **Tempo real:** Server-Sent Events alimentam direto o cache do TanStack Query (com fallback para polling).
- **Transcrição por plataforma:** `mlx-whisper` (Metal) no Apple Silicon e `faster-whisper` (CPU/CUDA) no resto — o `requirements.txt` escolhe sozinho.
- **Upload de vários GB:** o arquivo vai cru no corpo da requisição e é gravado em disco enquanto chega, sem multipart.
- **Frontend:** React 19, TypeScript, Vite, Tailwind 4, shadcn/ui (Radix) e TanStack Query.

</details>

### Estrutura de pastas

```
app/
  api/          rotas (vídeos, jobs, eventos SSE)
  services/     regras de negócio
  jobs/         fila persistente, worker e handlers
  pipeline/     ingestão, transcrição, funil, ranking e render 9:16
  models/       SQLAlchemy
  schemas/      Pydantic
  assets/       prompt do ranking, fonte Poppins e modelo de rosto
frontend/       React + TypeScript (Vite), nginx e Dockerfile próprios
alembic/        migrations do banco
scripts/        avaliação do ranking
tests/
```

---

## Desenvolvimento

```bash
# API
pytest
ruff check . && ruff format --check .

# Frontend
cd frontend && npm run typecheck && npm test
```

A documentação interativa da API fica em http://127.0.0.1:8000/docs.

**Avaliar o ranking** contra cortes escolhidos por uma pessoa (precision@k, recall e IoU temporal):

```bash
cp scripts/ground_truth.example.json ground_truth.json   # preencha com vídeos e cortes reais
python scripts/evaluate_ranking.py ground_truth.json
```

---

## Decisões e aprendizados

Testes com cultos reais que mudaram o projeto:

- **Whisper 4-bit entrou em loop de repetição**, repetindo a mesma palavra pelo resto do áudio. O padrão virou o `large-v3-turbo` 8-bit: cabe em 8 GB de RAM e é estável.
- **Pré-processar o áudio piorou a transcrição.** Com denoise + filtros, o mesmo trecho caiu de 575 palavras coerentes para 470, terminando em "– – – – E aí". A etapa existe, mas vem desligada.
- **Comparar em vez de pontuar um por um.** A primeira versão fazia até ~300 chamadas ao Claude por culto. Hoje é uma só, comparando os 30 finalistas.
- **Diversidade antes do LLM.** Janelas deslizantes geram muitos trechos parecidos; embeddings + MMR evitam gastar as vagas do Claude com variações da mesma ideia.

---

## Licença

MIT — ver [LICENSE](LICENSE). Fonte e modelo de terceiros em [app/assets/NOTICE.md](app/assets/NOTICE.md).
