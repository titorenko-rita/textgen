import asyncio
from sqlalchemy import text

from src.text_generator.db import SessionMaker
from src.text_generator.generate_for_event import generate_one_event
from src.logging.logger import get_logger

logger = get_logger("daily_check")


async def create_today_events(session):
    """
    Создаём события на сегодня для всех контактов с ДР.
    """

    logger.info("Ищем контакты с ДР сегодня...")

    q = text("""
INSERT INTO events (contact_id, date, channel, style, status)
SELECT
    c.id,
    CURRENT_DATE,
    c.preferred_channel,
    c.style,
    'pending'
FROM contacts c
WHERE
    EXTRACT(MONTH FROM c.birthday) = EXTRACT(MONTH FROM CURRENT_DATE)
AND EXTRACT(DAY FROM c.birthday) = EXTRACT(DAY FROM CURRENT_DATE)
AND NOT EXISTS (
    SELECT 1
    FROM events e
    WHERE e.contact_id = c.id
    AND e.date = CURRENT_DATE
)
    """)

    await session.execute(q)
    await session.commit()

    logger.info("События на сегодня созданы (если их не было)")


async def daily_check():

    async with SessionMaker() as session:

        logger.info("🔍 Проверяем события на сегодня...")

        # 1️⃣ создаём события
        await create_today_events(session)

        # 2️⃣ ищем события для генерации
        q = text("""
        SELECT id
        FROM public.events
        WHERE date = CURRENT_DATE
        AND status IN ('pending','retry')
        """)

        result = await session.execute(q)
        events = result.fetchall()

        if not events:
            logger.info("Сегодня событий нет")
            return

        logger.info(f"Найдено событий: {len(events)}")

        for event in events:
            event_id = event[0]

            logger.info(f"Генерируем сообщение для event {event_id}")

            try:
                await generate_one_event(session, event_id)
            except Exception as e:
                logger.error(f"Ошибка генерации event {event_id}: {e}")