"""Starts the server: python -m app"""

import uvicorn

from app.config import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(
        "app.main:production_app",
        factory=True,
        host=settings.listen_host,
        port=settings.port,
        # On SIGTERM, stop taking requests and give open ones time to finish.
        timeout_graceful_shutdown=settings.shutdown_timeout_s,
        # Every decision is already logged, and health checks would flood the log.
        access_log=False,
    )


if __name__ == "__main__":
    main()
