"""Garante que a CLI do Claude Code (`claude`, usada por
app/pipeline/claude_ranking.py via `claude -p`) está instalada e autenticada
antes do launcher subir o servidor — ver app/desktop_launcher.py.
"""

import logging
import shutil
import subprocess
import sys

logger = logging.getLogger(__name__)

_INSTALL_INSTRUCTIONS = (
    "A CLI do Claude Code não foi encontrada no PATH.\n"
    "Instale com: npm install -g @anthropic-ai/claude-code\n"
    "(ou veja https://docs.claude.com/claude-code para outras opções de instalação)\n"
    "Depois de instalar, feche e abra o app de novo."
)

# Comando leve e não-interativo só pra checar se a CLI já está autenticada,
# sem gastar com um prompt real.
_AUTH_CHECK_TIMEOUT_SECONDS = 20


def _is_claude_authenticated() -> bool:
    try:
        result = subprocess.run(
            ["claude", "-p", "ping", "--output-format", "json", "--tools", ""],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=_AUTH_CHECK_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        # Timeout aqui normalmente é a CLI esperando input de login interativo.
        return False
    return result.returncode == 0


def _open_interactive_login() -> None:
    logger.info("opening_claude_login_terminal")
    if sys.platform == "darwin":
        subprocess.run(
            ["osascript", "-e", 'tell application "Terminal" to do script "claude login"'],
            check=True,
        )
    elif sys.platform == "win32":
        subprocess.run(["cmd", "/c", "start", "cmd", "/k", "claude login"], check=True)
    else:
        raise RuntimeError("Login interativo automático só é suportado no macOS e Windows.")


def ensure_claude_cli_ready() -> None:
    """Levanta RuntimeError com uma mensagem acionável se a CLI não estiver
    pronta pra uso; caso precise de login, abre um terminal interativo e
    bloqueia até o usuário confirmar que terminou."""
    if shutil.which("claude") is None:
        raise RuntimeError(_INSTALL_INSTRUCTIONS)

    if _is_claude_authenticated():
        logger.info("claude_cli_ready")
        return

    print("A CLI do Claude Code precisa de login. Abrindo uma janela de terminal para `claude login`...")
    _open_interactive_login()
    input("Depois de completar o login na janela de terminal aberta, volte aqui e pressione Enter para continuar...")

    if not _is_claude_authenticated():
        raise RuntimeError(
            "Não foi possível confirmar o login da CLI do Claude Code. Rode `claude login` manualmente e tente de novo."
        )
    logger.info("claude_cli_ready_after_login")
