import asyncio
from datetime import datetime, time

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.scheduler.daily_check import daily_check
from src.logging.logger import setup_logging, get_logger


setup_logging()
logger = get_logger("scheduler")


SCHEDULE_TIME = time(14, 30)


async def check_missed_run():
    """
    Проверяем — не пропустили ли сегодняшнюю проверку.
    """

    now = datetime.now().time()

    if now > SCHEDULE_TIME:
        logger.info("⏰ Возможен пропущенный запуск. Проверяем события...")
        await daily_check()
    else:
        logger.info("Сегодняшний запуск ещё впереди")


async def start_scheduler():

    scheduler = AsyncIOScheduler()

    scheduler.add_job(
        daily_check,
        "cron",
        hour=SCHEDULE_TIME.hour,
        minute=SCHEDULE_TIME.minute,
    )

    scheduler.start()

    logger.info("📅 Планировщик запущен")
    logger.info("⏰ Проверка событий каждый день в 14:30")

    while True:
        await asyncio.sleep(3600)


async def main():

    logger.info("🚀 Сервис запускается")

    await check_missed_run()

    await start_scheduler()


if __name__ == "__main__":
    asyncio.run(main())