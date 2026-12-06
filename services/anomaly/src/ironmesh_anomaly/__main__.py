"""Entry point: ``python -m ironmesh_anomaly`` (or the ``ironmesh-anomaly`` script)."""

from __future__ import annotations

import asyncio

import uvicorn

from .app import build_components, create_app
from .config import Settings
from .observability import configure_logging, configure_tracing


async def serve(settings: Settings) -> None:
    # The asyncpg pool and the Kafka clients are bound to the loop they are created in, so the
    # components are built in the same loop uvicorn serves from (a separate asyncio.run() loop
    # left the pool on a closed loop: "another operation is in progress" at startup).
    components = await build_components(settings)
    app = create_app(components)
    config = uvicorn.Config(
        app,
        host=settings.listen_host,
        port=settings.listen_port,
        log_config=None,
        access_log=False,
        proxy_headers=False,
    )
    await uvicorn.Server(config).serve()


def main() -> None:
    settings = Settings()
    configure_logging(settings.service_name, settings.log_level, settings.log_format)
    configure_tracing(settings.service_name, settings.otlp_endpoint)
    asyncio.run(serve(settings))


if __name__ == "__main__":
    main()
