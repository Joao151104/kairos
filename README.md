# Betesda Clips

Pipeline para transcrever cultos/vídeos e gerar cortes (clips) automaticamente, com backend em FastAPI + SQLite e frontend estático (HTML/CSS/JS, sem build step).

## Requisitos

- Python 3.11+ (recomendado)
- macOS Apple Silicon (usa `mlx-whisper` via Metal) **ou** Windows/Linux/Intel Mac (usa `faster-whisper` via CPU/CUDA) — a dependência certa é escolhida automaticamente pelo `requirements.txt`
- Uma chave de API da Anthropic (`ANTHROPIC_API_KEY`) configurada no ambiente

## Setup

```bash
# 1. Criar e ativar um virtualenv
python3 -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Configurar variáveis de ambiente
cp .env.example .env
# edite o .env se quiser trocar o modelo do Whisper, o modelo Claude, etc.

# 4. Exportar a chave da Anthropic (não vai no .env)
export ANTHROPIC_API_KEY="sk-ant-..."
```

Por padrão o app usa um SQLite criado automaticamente no diretório de dados do usuário (`~/Library/Application Support/BetesdaClips` no macOS, `%APPDATA%\BetesdaClips` no Windows) — não precisa criar banco manualmente. Só defina `DATABASE_URL` no `.env` se quiser usar Postgres.

## Rodando em desenvolvimento

Aplique as migrations do Alembic (cria/atualiza o schema do banco):

```bash
alembic upgrade head
```

Suba o servidor:

```bash
uvicorn app.main:app --reload
```

Acesse **a** — o frontend é servido estaticamente pelo próprio backend, na mesma porta (não precisa rodar nada separado em `frontend/`).

## Testes

```bash
pytest
```

## Build do executável desktop (opcional)

O app pode ser empacotado como executável standalone (PyInstaller), que sobe o backend localmente e abre o navegador automaticamente:

```bash
# macOS (precisa rodar num Mac, sem cross-compile)
./scripts/build_macos.sh

# Windows
scripts/build_windows.ps1
```

O executável final fica em `dist/`.

## Estrutura

- `app/` — backend FastAPI (API, pipeline de transcrição/geração de clips, modelos, config)
- `frontend/` — SPA estática servida pelo backend
- `alembic/` — migrations do banco
- `scripts/` — utilitários de build e manutenção
- `packaging/` — specs do PyInstaller
- `tests/` — testes automatizados (pytest)
