"""Run the VK bot and marketplace in one hosting container."""

import asyncio
import json
import os
import secrets
import signal
import sys
from pathlib import Path

from aiohttp import web

from market_api import create_app


ROOT = Path(__file__).resolve().parent


def configured_app():
    data_dir = Path(os.environ.get("DATA_DIR") or ROOT / "data").resolve()
    # The bot starts with a different cwd; both processes must inherit the same path.
    os.environ["DATA_DIR"] = str(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    secret = os.environ.get("VK_APP_SECRET", "")
    token = os.environ.get("VK_TOKEN", "")
    app_id = os.environ.get("VK_APP_ID", "54848001")
    database = Path(os.environ.get("MARKET_DB") or data_dir / "market.sqlite3").resolve()
    config = json.loads((ROOT / "admin_config.json").read_text(encoding="utf-8"))
    app = create_app(
        database,
        secret or secrets.token_urlsafe(32),
        app_id,
        allowed_origins=os.environ.get("MARKET_ALLOWED_ORIGINS", "").split(),
        admin_ids=set(config["adminIds"]),
        serve_static=False,
        owner_id=config["superAdminId"],
        legacy_clan_settings=data_dir / "clan_settings.json",
        orders_dir=data_dir,
    )
    missing = [name for name in ("VK_TOKEN", "VK_APP_SECRET") if not os.environ.get(name)]

    @web.middleware
    async def require_configuration(request, handler):
        if request.path == "/api/orders" and request.method == "POST" and not token:
            return web.json_response({"error": "Отправка художникам временно недоступна."}, status=503)
        if not secret and request.path.startswith("/api/") and request.method in {"POST", "DELETE"}:
            return web.json_response(
                {"error": "Запись будет доступна после настройки ключа приложения на сервере."}, status=503
            )
        return await handler(request)

    async def health(request):
        return web.json_response({"status": "setup" if missing else "ready", "missing": missing})

    app.middlewares.append(require_configuration)
    app.router.add_get("/health", health)
    app.router.add_static("/", ROOT / "miniapp")
    return app, bool(token), missing


async def run():
    app, bot_enabled, missing = configured_app()
    if missing:
        print("Требуется настроить секреты Amvera: " + ", ".join(missing), flush=True)
    runner = web.AppRunner(app)
    process = None
    waits = []
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            pass
    try:
        await runner.setup()
        await web.TCPSite(
            runner, os.environ.get("MARKET_HOST", "0.0.0.0"),
            int(os.environ.get("MARKET_PORT", os.environ.get("PORT", "80"))),
        ).start()
        waits.append(asyncio.create_task(stop.wait()))
        if bot_enabled:
            database = Path(os.environ.get("MARKET_DB") or Path(os.environ["DATA_DIR"]) / "market.sqlite3").resolve()
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-u", str(ROOT / "bot.py"), cwd=str(ROOT),
                env={**os.environ, "ART_ORDER_DATABASE": str(database)},
            )
            child_wait = asyncio.create_task(process.wait())
            waits.append(child_wait)
            await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
            if child_wait.done() and not stop.is_set():
                raise RuntimeError(f"Бот остановился с кодом {process.returncode}. Требуется перезапуск приложения.")
        else:
            await waits[0]
    finally:
        if process and process.returncode is None:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=10)
            except asyncio.TimeoutError:
                process.kill()
                await process.wait()
        for task in waits:
            task.cancel()
        await asyncio.gather(*waits, return_exceptions=True)
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
