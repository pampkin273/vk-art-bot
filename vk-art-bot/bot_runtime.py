"""Run polling and background jobs without vkbottle's broken task logger."""

import asyncio
import re


def failure_details(error):
    """Report only an allowlist of API metadata, never URLs, tokens or local values."""
    details = [type(error).__name__]
    code = getattr(error, "code", None)
    if isinstance(code, int):
        details.append(f"VK code={code}")
    params = getattr(error, "request_params", {})
    method = params.get("method", "") if isinstance(params, dict) else ""
    if isinstance(method, str) and re.fullmatch(r"[A-Za-z]+\.[A-Za-z]+", method):
        details.append(f"method={method}")
    extras = getattr(error, "kwargs", {})
    subcode = extras.get("error_subcode") if isinstance(extras, dict) else None
    if isinstance(subcode, int):
        details.append(f"subcode={subcode}")
    return ", ".join(details)


async def run_bot(bot, *, on_ready=(), workers=()):
    tasks = []
    try:
        # Fail before sending startup messages if the community cannot use polling.
        await bot.polling.get_server()
        print(f"[INFO] Long Poll подключён, сообщество {bot.polling.group_id}.", flush=True)
        for callback in on_ready:
            await callback()

        async def polling():
            await bot.run_polling()
            raise RuntimeError("Long Poll stopped unexpectedly")

        tasks = [asyncio.create_task(polling())]
        tasks.extend(asyncio.create_task(callback()) for callback in workers)
        await asyncio.gather(*tasks)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await bot.api.http_client.close()
