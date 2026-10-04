"""Ponto de entrada do executável empacotado (PyInstaller) — sobe o backend
localmente, abre o navegador e cria o schema do banco na primeira execução.
Mesmo código pra macOS e Windows; ver packaging/ e scripts/build_*.
"""

import logging
import socket
import threading
import time
import webbrowser

import uvicorn

from app.claude_cli_setup import ensure_claude_cli_ready
from app.database import Base, engine
from app.logging_config import setup_logging
from app.models import video as _video  # noqa: F401 — registra Video em Base.metadata antes do create_all

logger = logging.getLogger(__name__)


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    setup_logging()

    try:
        ensure_claude_cli_ready()
    except RuntimeError as exc:
        print(f"\n{exc}\n")
        input("Pressione Enter para sair...")
        return

    # Fluxo do executável empacotado: cria o schema direto do metadata (sem
    # Alembic) já que é sempre um SQLite novo, de único usuário. Alembic
    # continua sendo usado no fluxo de desenvolvimento do repo (ver alembic/).
    Base.metadata.create_all(engine)

    from app.main import app  # import tardio: só depois do schema existir

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="info")
    server = uvicorn.Server(config)

    server_thread = threading.Thread(target=server.run, daemon=True)
    server_thread.start()

    while not server.started:
        time.sleep(0.1)

    url = f"http://127.0.0.1:{port}"
    logger.info("opening_browser", extra={"url": url})
    webbrowser.open(url)

    try:
        while server_thread.is_alive():
            server_thread.join(timeout=1.0)
    except KeyboardInterrupt:
        server.should_exit = True
        server_thread.join()


if __name__ == "__main__":
    main()
