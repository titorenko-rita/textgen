import argparse
import asyncio
from sqlalchemy import text

from .db import SessionMaker
from .generation_types import GenerateRequest

# NEW: единая точка генерации (LLM -> fallback templates)
from .text_service import TextService


def to_percent(grammar_score):
    if grammar_score is None:
        return None
    # grammar_score у тебя 0..1, в БД integer -> 0..100
    return int(round(float(grammar_score) * 100))


async def fetch_holiday_name(session, holiday_id: int) -> str | None:
    """
    Мягко пытаемся взять название праздника из таблицы holidays.
    Если таблица/поле не совпадут — просто вернём None.
    """
    try:
        q = text("SELECT name FROM public.holidays WHERE id = :id AND (is_deleted = false OR is_deleted IS NULL)")
        r = await session.execute(q, {"id": holiday_id})
        row = r.first()
        return row[0] if row else None
    except Exception:
        return None


async def pick_responsible_editor_id(session) -> int | None:
    """
    Выбираем responsible_id для approval_queue.
    1) Пытаемся найти конкретного редактора по tg_id (твой id).
    2) Если его нет — берём любого активного Editor.
    """
    # 1) твой tg_id
    q_me = text("""
        SELECT id
        FROM public.users
        WHERE tg_id = :tg_id
          AND role = 'Editor'
          AND (is_deleted = false OR is_deleted IS NULL)
          AND (is_active = true OR is_active IS NULL)
        ORDER BY id ASC
        LIMIT 1;
    """)
    r_me = await session.execute(q_me, {"tg_id": 1215166843})
    row_me = r_me.first()
    if row_me:
        return int(row_me[0])

    # 2) любой активный Editor
    q_any = text("""
        SELECT id
        FROM public.users
        WHERE role = 'Editor'
          AND (is_deleted = false OR is_deleted IS NULL)
          AND (is_active = true OR is_active IS NULL)
        ORDER BY id ASC
        LIMIT 1;
    """)
    r_any = await session.execute(q_any)
    row_any = r_any.first()
    return int(row_any[0]) if row_any else None


async def generate_one_event(session, event_id: int, force: bool = False):
    # 1) Получаем event + contact
    q = text("""
        SELECT
            e.id,
            e.contact_id,
            e.holiday_id,
            e.date,
            e.channel,
            e.style,
            e.status,
            c.first_name,
            c.last_name,
            c.middle_name,
            c.gender,
            c.birthday,
            c.tg_username,
            c.email
        FROM public.events e
        JOIN public.contacts c ON c.id = e.contact_id
        WHERE e.id = :event_id
          AND e.is_deleted = false
          AND (c.is_deleted = false OR c.is_deleted IS NULL)
          AND (c.is_active = true OR c.is_active IS NULL)
        LIMIT 1;
    """)
    r = await session.execute(q, {"event_id": event_id})
    row = r.first()
    if not row:
        print(f"❌ event_id={event_id}: не найдено (или удалено/контакт неактивен)")
        return

    (
        e_id, contact_id, holiday_id, e_date, channel, style, status,
        first_name, last_name, middle_name, gender, birthday, tg_username, email
    ) = row

    # 2) Проверка: есть ли уже messages для этого event
    q2 = text("""
        SELECT id, template_id, rendered_text, used_model, grammar_score
        FROM public.messages
        WHERE event_id = :event_id
          AND is_deleted = false
        ORDER BY id DESC
        LIMIT 1;
    """)
    r2 = await session.execute(q2, {"event_id": int(e_id)})
    existing_msg = r2.first()

    # Если сообщение уже есть — не генерим заново, но ПОЗЖЕ всё равно создадим approval_queue (если нет)
    if existing_msg and not force:
        message_id = int(existing_msg[0])
        print(f"⏭ event_id={e_id}: message уже существует (message_id={message_id}), генерацию пропускаю")
    else:
        if existing_msg and force:
            print(f"🔁 event_id={e_id}: message уже существует, но --force включён → перегенерирую")
        message_id = None

    # 3) Нормализуем поля
    style_norm = (style or "business").strip().lower()      # business/friendly/official
    channel_norm = (channel or "telegram").strip().lower()  # telegram/email

    # Имя: для генератора достаточно имени, но можно расширить
    name = (first_name or "").strip() or "Коллега"

    # 4) Определяем category + holiday_name
    if holiday_id is None:
        category = "birthday"
        holiday_name = "днём рождения"
    else:
        category = "holiday"
        holiday_name = await fetch_holiday_name(session, int(holiday_id)) or "праздником"

    # 5) Формируем запрос генератору
    req = GenerateRequest(
        contact_id=int(contact_id),
        name=name,
        style=style_norm,
        channel=channel_norm,
        holiday_id=category,          # birthday/holiday
        holiday_name=holiday_name,
        wishes=["счастья", "здоровья", "успехов"],
    )

    # 6-8) Генерация + сохранение messages (LLM -> fallback templates)
    if message_id is None:
        svc = TextService(session)
        res = await svc.generate(req)  # TextServiceResult: rendered_text, used_model, template_id, grammar_score, cache_hit

        grammar_percent = to_percent(res.grammar_score)

        # перед созданием нового сообщения: помечаем предыдущие как удалённые
        upsert = text("""
            INSERT INTO public.messages (event_id, template_id, rendered_text, used_model, grammar_score, is_deleted, created_at)
            VALUES (:event_id, :template_id, :rendered_text, :used_model, :grammar_score, false, CURRENT_TIMESTAMP)
            ON CONFLICT (event_id) DO UPDATE
            SET template_id   = EXCLUDED.template_id,
                rendered_text = EXCLUDED.rendered_text,
                used_model    = EXCLUDED.used_model,
                grammar_score = EXCLUDED.grammar_score,
                is_deleted    = false,
                created_at    = CURRENT_TIMESTAMP
            RETURNING id;
        """)

        rr = await session.execute(upsert, {
            "event_id": int(e_id),
            "template_id": int(res.template_id) if res.template_id else None,
            "rendered_text": res.rendered_text,
            "used_model": res.used_model,
            "grammar_score": grammar_percent,
        })
        message_id = int(rr.scalar_one())

        print(f"✅ event_id={e_id}: создан messages.id={message_id}, used_model={res.used_model}")
    else:
        # если сообщения уже есть — повторно не генерим
        pass

    # 9) Обновляем event.status -> partial (только из pending/retry)
    upd = text("""
        UPDATE public.events
        SET status = 'partial', updated_at = CURRENT_TIMESTAMP
        WHERE id = :event_id
          AND status IN ('pending', 'retry');
    """)
    await session.execute(upd, {"event_id": int(e_id)})

    # 9.5) approval_queue: не создавать дубль (только активные pending/edited)
    q_appr = text("""
        SELECT id, status
        FROM public.approval_queue
        WHERE event_id = :event_id
          AND is_deleted = false
          AND status IN ('pending', 'edited')
        ORDER BY id DESC
        LIMIT 1;
    """)
    r_appr = await session.execute(q_appr, {"event_id": int(e_id)})
    existing_appr = r_appr.first()

    if existing_appr:
        print(f"ℹ️ event_id={e_id}: уже есть approval_queue.id={existing_appr[0]}, не создаю повторно")
    else:
        ins_appr = text("""
            INSERT INTO public.approval_queue (event_id, responsible_id, status, comment, is_deleted)
            VALUES (:event_id, :responsible_id, 'pending', NULL, false)
            RETURNING id;
        """)
        responsible_id = await pick_responsible_editor_id(session)

        rr_appr = await session.execute(ins_appr, {
            "event_id": int(e_id),
            "responsible_id": responsible_id,
        })
        appr_id = rr_appr.scalar_one()

        if responsible_id is None:
            print(f"📝 event_id={e_id}: создан approval_queue.id={appr_id} без responsible_id (Editor не найден)")
        else:
            print(f"📝 event_id={e_id}: создан approval_queue.id={appr_id}, responsible_id={responsible_id}")

    await session.commit()
    print(f"✅ event_id={e_id}: готово. messages.id={message_id} (new={existing_msg is None})")
    print("-" * 60)


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--event-id", type=int, default=None, help="Обработать конкретный event_id")
    parser.add_argument("--today", action="store_true", help="Обработать все события на сегодня со status='pending'/'retry'")
    parser.add_argument("--force", action="store_true", help="Перегенерировать даже если message уже существует")

    args = parser.parse_args()

    async with SessionMaker() as session:
        if args.event_id:
            await generate_one_event(session, args.event_id, force=args.force)
            return

        # По умолчанию — today
        q = text("""
            SELECT id
            FROM public.events
            WHERE date = CURRENT_DATE
              AND status IN ('pending', 'retry')
              AND is_deleted = false
            ORDER BY id ASC;
        """)
        r = await session.execute(q)
        ids = [row[0] for row in r.fetchall()]

        if not ids:
            print("ℹ️ Нет events на сегодня со статусом pending/retry")
            return

        for eid in ids:
            try:
                await generate_one_event(session, int(eid), force=args.force)
            except Exception as e:
                await session.rollback()
                print(f"❌ event_id={eid}: ошибка генерации/сохранения: {e}")


if __name__ == "__main__":
    asyncio.run(main())