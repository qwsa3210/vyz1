import os
import asyncio
from typing import Final

from aiogram import Bot, Dispatcher, Router
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.types import Message
from aiogram.client.default import DefaultBotProperties

from status_checker import get_position_and_contracts_before, DEFAULT_URL
from status_checker_spbgmu import (
    get_position_and_contracts_before_spbgmu,
    get_position_contracts_and_flag_spbgmu,
)
from status_checker_gpmu import get_position_and_contracts_before_gpmu


TELEGRAM_BOT_TOKEN: Final[str] = os.getenv("TELEGRAM_BOT_TOKEN", "")

router = Router()


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    return


@router.message(Command("status_gpmu"))
async def cmd_status_gpmu(message: Message) -> None:
    import re
    # Robustly extract first 6-8 digit number from the message
    m = re.search(r"\b(\d{6,8})\b", message.text or "")
    target = int(m.group(1)) if m else 3863206

    # no pre-message
    try:
        pos, cnt, flag = get_position_and_contracts_before_gpmu(target)
    except Exception as exc:  # noqa: BLE001
        await message.answer(f"Ошибка при обработке: {exc}")
        return

    if pos is None:
        await message.answer(f"Код {target} не найден в списке (ГПМУ)")
        return

    await message.answer(
        f"Код: <b>{target}</b>\nПозиция (ГПМУ): <b>{pos}</b>\nДоговоры до него (утвержд.): <b>{cnt}</b>",
        parse_mode=ParseMode.HTML,
    )



@router.message(Command("status_szgmu"))
async def cmd_status(message: Message) -> None:
    """Usage: /status_szgmu [код]. Default code 3863206."""
    parts = message.text.split()
    try:
        target = int(parts[1]) if len(parts) > 1 else 3863206
    except Exception:
        await message.answer("Укажите корректный код: /status_szgmu 3863206")
        return

    # no pre-message
    try:
        pos, cnt = get_position_and_contracts_before(target, url=DEFAULT_URL)
    except Exception as exc:  # noqa: BLE001
        await message.answer(f"Ошибка при обработке: {exc}")
        return

    if pos is None:
        await message.answer(f"Код {target} не найден в списке")
        return

    await message.answer(
        f"Код {target}\nПозиция: <b>{pos}</b>\nЗаключили договор до него: <b>{cnt}</b>",
        parse_mode=ParseMode.HTML,
    )


@router.message(Command("status_spbgmu"))
async def cmd_status_spbgmu(message: Message) -> None:
    parts = message.text.split()
    try:
        target = int(parts[1]) if len(parts) > 1 else 3863206
    except Exception:
        await message.answer("Укажите корректный код: /status_spbgmu 3863206")
        return

    # no pre-message
    try:
        pos, cnt, flag = get_position_contracts_and_flag_spbgmu(target)
    except Exception as exc:  # noqa: BLE001
        await message.answer(f"Ошибка при обработке: {exc}")
        return

    if pos is None:
        await message.answer(f"Код {target} не найден в списке (1СПбГМУ)")
        return

    await message.answer(
        f"Код {target}\nПозиция (1СПбГМУ): <b>{pos}</b>\nЗаключили договор до него: <b>{cnt}</b>\nДоговор: <b>{flag or '—'}</b>",
        parse_mode=ParseMode.HTML,
    )


async def main() -> None:
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("Установите переменную окружения TELEGRAM_BOT_TOKEN")

    bot = Bot(token=TELEGRAM_BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher()
    dp.include_router(router)

    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())

