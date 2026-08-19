"""Punto de entrada: levanta el servidor MCP de Discord vía uvicorn."""

from __future__ import annotations

import logging

import uvicorn
from dotenv import load_dotenv

from .config import Config
from .server import build_app


def main() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO)
    config = Config.from_env()

    if config.mcp_auth_token is None:
        logging.getLogger(__name__).warning(
            "MCP_AUTH_TOKEN no está configurado: el servidor MCP quedará sin autenticación. "
            "No lo expongas así en producción."
        )

    app = build_app(config)
    uvicorn.run(app, host=config.host, port=config.port, log_level="info")


if __name__ == "__main__":
    main()
