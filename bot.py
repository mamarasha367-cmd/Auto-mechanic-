import asyncio
import json
import os
import random
import re
import logging
from groq import AsyncGroq
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import CommandStart, Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.utils.markdown import hbold

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher(storage=MemoryStorage())
groq_client = AsyncGroq(api_key=GROQ_API_KEY)

TOPICS = {
    "engine": "🔧 Двигатель",
    "suspension": "🔩 Подвеска",
    "brakes": "🛑 Тормоза",
    "electrical": "⚡ Электрика",
    "transmission": "⚙️ Трансмиссия",
    "cooling": "❄️ Охлаждение",
    "fuel": "⛽ Топливная система",
    "diagnostics": "🔍 Диагностика",
}

DIFFICULTIES = {
    "beginner": "⭐ Новичок",
    "intermediate": "⭐⭐ Средний",
    "advanced": "⭐⭐⭐ Продвинутый",
}

TOPIC_DESCRIPTIONS = {
    "engine": "двигатель внутреннего сгорания: принцип работы, поршни, клапаны, ГРМ, масляная система, типичные неисправности и симптомы",
    "suspension": "подвеска автомобиля: виды подвески, амортизаторы, пружины, рычаги, ступичные подшипники, диагностика по симптомам",
    "brakes": "тормозная система: дисковые и барабанные тормоза, тормозные колодки, суппорты, тормозная жидкость, ABS, диагностика",
    "electrical": "электрическая система: аккумулятор, генератор, стартер, предохранители, проводка, датчики, бортовой компьютер",
    "transmission": "трансмиссия: механическая и автоматическая КПП, сцепление, карданный вал, дифференциал, ШРУС, симптомы неисправностей",
    "cooling": "система охлаждения: радиатор, помпа, термостат, расширительный бачок, антифриз, перегрев двигателя, диагностика",
    "fuel": "топливная система: топливный насос, форсунки, топливный фильтр, дроссельная заслонка, лямбда-зонд, проблемы с запуском",
    "diagnostics": "диагностика автомобиля: OBD-коды ошибок, работа со сканером, интерпретация симптомов, порядок диагностики неисправностей",
}

DIFFICULTY_DESCRIPTIONS = {
    "beginner": "БАЗОВЫЙ уровень. Вопросы о названиях деталей, их основных функциях и простых симптомах. Подходит для новичков.",
    "intermediate": "СРЕДНИЙ уровень. Вопросы о принципах работы систем, причинах неисправностей, последовательности диагностики.",
    "advanced": "ПРОДВИНУТЫЙ уровень. Сложные ситуационные вопросы из реального автосервиса: нестандартные симптомы, комплексная диагностика, редкие неисправности.",
}


class QuizState(StatesGroup):
    choosing_topic = State()
    choosing_difficulty = State()
    in_quiz = State()


# ─── Генерация вопроса через Groq ───────────────────────────────────────────

async def generate_question(topic: str, difficulty: str, previous: list[str]) -> dict:
    prev_text = ""
    if previous:
        prev_text = f"\n\nУЖЕ ЗАДАННЫЕ ВОПРОСЫ (строго не повторять и не перефразировать):\n" + "\n".join(f"- {q}" for q in previous[-8:])

    prompt = f"""Ты — опытный преподаватель в автомеханическом колледже с 20-летним стажем работы в автосервисе.

Создай один тестовый вопрос для тренажёра по теме: {TOPIC_DESCRIPTIONS[topic]}

Уровень сложности: {DIFFICULTY_DESCRIPTIONS[difficulty]}
{prev_text}

ТРЕБОВАНИЯ К ВОПРОСУ:
- Вопрос должен быть практическим — из реальной жизни автомеханика
- Формулировка чёткая, однозначная, без двусмысленности
- Вопрос должен проверять понимание, а не зазубривание
- Можно описывать симптом и спрашивать причину — это самый полезный формат

ТРЕБОВАНИЯ К ВАРИАНТАМ ОТВЕТА:
- Ровно 3 варианта (A, B, C)
- Только ОДИН правильный
- Остальные два — правдоподобные, но неверные (типичные заблуждения или похожие, но неточные ответы)
- Все варианты примерно одинаковой длины

ТРЕБОВАНИЯ К ОБЪЯСНЕНИЮ:
- 2-4 предложения
- Объясни ПОЧЕМУ правильный ответ верный
- Добавь практический совет или интересный факт для запоминания
- Пиши как опытный наставник, не как учебник

Отвечай ТОЛЬКО в формате JSON, без markdown, без лишних символов:
{{
  "question": "текст вопроса",
  "A": "первый вариант",
  "B": "второй вариант",
  "C": "третий вариант",
  "correct": "A",
  "explanation": "подробное объяснение"
}}"""

    response = await groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=[{"role": "user", "content": prompt}],
        temperature=0.8,
        max_tokens=1000,
    )

    raw = response.choices[0].message.content.strip()
    # Убираем возможные markdown-блоки
    raw = re.sub(r"```json|```", "", raw).strip()
    return json.loads(raw)


# ─── Клавиатуры ─────────────────────────────────────────────────────────────

def topics_keyboard() -> InlineKeyboardMarkup:
    buttons = []
    items = list(TOPICS.items())
    for i in range(0, len(items), 2):
        row = []
        for key, label in items[i:i+2]:
            row.append(InlineKeyboardButton(text=label, callback_data=f"topic:{key}"))
        buttons.append(row)
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def difficulties_keyboard() -> InlineKeyboardMarkup:
    buttons = [[InlineKeyboardButton(text=label, callback_data=f"diff:{key}")]
               for key, label in DIFFICULTIES.items()]
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def answers_keyboard(q_data: dict, answered: bool = False) -> InlineKeyboardMarkup:
    if answered:
        return InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="➡️ Следующий вопрос", callback_data="next")],
            [InlineKeyboardButton(text="🏁 Завершить сессию", callback_data="finish")],
        ])
    buttons = []
    for key in ["A", "B", "C"]:
        buttons.append([InlineKeyboardButton(
            text=f"{key}. {q_data[key]}",
            callback_data=f"answer:{key}"
        )])
    buttons.append([InlineKeyboardButton(text="🏁 Завершить", callback_data="finish")])
    return InlineKeyboardMarkup(inline_keyboard=buttons)


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Начать тренировку", callback_data="start_quiz")],
        [InlineKeyboardButton(text="📊 Моя статистика", callback_data="stats")],
    ])


# ─── Handlers ───────────────────────────────────────────────────────────────

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    name = message.from_user.first_name or "механик"
    text = (
        f"👋 Привет, {hbold(name)}!\n\n"
        f"Я — <b>АвтоМех Тренер</b> 🔧\n"
        f"Помогу тебе прокачать знания по устройству автомобиля.\n\n"
        f"Каждый вопрос генерируется ИИ специально для тебя — "
        f"практические задачи из реального автосервиса.\n\n"
        f"Готов начать?"
    )
    await message.answer(text, reply_markup=main_menu_keyboard(), parse_mode="HTML")


@dp.message(Command("menu"))
async def cmd_menu(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("📋 Главное меню:", reply_markup=main_menu_keyboard())


@dp.callback_query(F.data == "start_quiz")
async def cb_start_quiz(callback: CallbackQuery, state: FSMContext):
    await state.set_state(QuizState.choosing_topic)
    await callback.message.edit_text(
        "📚 <b>Выбери тему для тренировки:</b>",
        reply_markup=topics_keyboard(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("topic:"))
async def cb_topic(callback: CallbackQuery, state: FSMContext):
    topic = callback.data.split(":")[1]
    await state.update_data(topic=topic)
    await state.set_state(QuizState.choosing_difficulty)
    await callback.message.edit_text(
        f"✅ Тема: <b>{TOPICS[topic]}</b>\n\n🎯 <b>Выбери уровень сложности:</b>",
        reply_markup=difficulties_keyboard(),
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("diff:"))
async def cb_difficulty(callback: CallbackQuery, state: FSMContext):
    diff = callback.data.split(":")[1]
    data = await state.get_data()
    topic = data["topic"]

    await state.update_data(
        difficulty=diff,
        score=0,
        total=0,
        streak=0,
        max_streak=0,
        previous_questions=[],
    )
    await state.set_state(QuizState.in_quiz)

    await callback.message.edit_text(
        f"✅ Тема: <b>{TOPICS[topic]}</b>\n"
        f"✅ Уровень: <b>{DIFFICULTIES[diff]}</b>\n\n"
        f"⏳ Генерирую первый вопрос...",
        parse_mode="HTML"
    )
    await send_question(callback.message, state)


async def send_question(message: Message, state: FSMContext):
    data = await state.get_data()
    topic = data["topic"]
    difficulty = data["difficulty"]
    previous = data.get("previous_questions", [])
    score = data.get("score", 0)
    total = data.get("total", 0)
    streak = data.get("streak", 0)

    try:
        q = await generate_question(topic, difficulty, previous)
    except Exception as e:
        logger.error(f"Generation error: {e}")
        await message.answer(
            "⚠️ Не удалось сгенерировать вопрос. Попробуй ещё раз.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="🔄 Повторить", callback_data="next")],
                [InlineKeyboardButton(text="🏠 В меню", callback_data="finish")],
            ])
        )
        return

    await state.update_data(current_question=q)

    streak_text = f"  🔥 ×{streak}" if streak >= 2 else ""
    score_text = f"✅ {score}/{total}" if total > 0 else "Первый вопрос"

    header = (
        f"{TOPICS[topic]}  |  {DIFFICULTIES[difficulty]}\n"
        f"{score_text}{streak_text}\n"
        f"{'─' * 30}\n\n"
    )

    question_text = header + f"❓ <b>{q['question']}</b>"

    await message.answer(
        question_text,
        reply_markup=answers_keyboard(q),
        parse_mode="HTML"
    )


@dp.callback_query(F.data.startswith("answer:"), QuizState.in_quiz)
async def cb_answer(callback: CallbackQuery, state: FSMContext):
    chosen = callback.data.split(":")[1]
    data = await state.get_data()
    q = data.get("current_question")

    if not q:
        await callback.answer("Вопрос не найден, попробуй ещё раз")
        return

    correct = q["correct"]
    is_correct = chosen == correct

    score = data.get("score", 0)
    total = data.get("total", 0)
    streak = data.get("streak", 0)
    max_streak = data.get("max_streak", 0)
    previous = data.get("previous_questions", [])

    total += 1
    if is_correct:
        score += 1
        streak += 1
        max_streak = max(max_streak, streak)
    else:
        streak = 0

    previous.append(q["question"])

    await state.update_data(
        score=score, total=total,
        streak=streak, max_streak=max_streak,
        previous_questions=previous,
        current_question=None,
    )

    # Формируем результат
    if is_correct:
        result_icon = "✅"
        result_text = "<b>Верно!</b>"
        if streak >= 5:
            result_text += f" 🔥 Серия {streak}!"
        elif streak >= 3:
            result_text += f" 🔥 {streak} подряд!"
    else:
        result_icon = "❌"
        result_text = f"<b>Неверно.</b> Правильный ответ: <b>{correct}. {q[correct]}</b>"

    # Показываем все варианты с отметками
    options_text = ""
    for key in ["A", "B", "C"]:
        if key == correct:
            mark = "✅"
        elif key == chosen and not is_correct:
            mark = "❌"
        else:
            mark = "◻️"
        options_text += f"{mark} <b>{key}.</b> {q[key]}\n"

    accuracy = round((score / total) * 100) if total > 0 else 0

    full_text = (
        f"{result_icon} {result_text}\n\n"
        f"{options_text}\n"
        f"💡 <b>Объяснение:</b>\n{q['explanation']}\n\n"
        f"📊 Счёт: {score}/{total} ({accuracy}%)"
    )

    await callback.message.edit_text(
        full_text,
        reply_markup=answers_keyboard(q, answered=True),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "next", QuizState.in_quiz)
async def cb_next(callback: CallbackQuery, state: FSMContext):
    await callback.message.answer("⏳ Генерирую следующий вопрос...")
    await callback.answer()
    await send_question(callback.message, state)


@dp.callback_query(F.data == "finish")
async def cb_finish(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    score = data.get("score", 0)
    total = data.get("total", 0)
    max_streak = data.get("max_streak", 0)
    topic = data.get("topic")
    difficulty = data.get("difficulty")

    await state.clear()

    if total == 0:
        await callback.message.edit_text(
            "Ты не ответил ни на один вопрос. Возвращайся, когда будешь готов! 💪",
            reply_markup=main_menu_keyboard()
        )
        await callback.answer()
        return

    accuracy = round((score / total) * 100)

    if accuracy >= 90:
        grade = "🏆 Отлично! Ты настоящий профи!"
    elif accuracy >= 70:
        grade = "👍 Хорошо! Есть куда расти."
    elif accuracy >= 50:
        grade = "📚 Неплохо, но стоит повторить тему."
    else:
        grade = "💪 Не сдавайся! Практика — путь к мастерству."

    topic_name = TOPICS.get(topic, "Неизвестно") if topic else "—"
    diff_name = DIFFICULTIES.get(difficulty, "Неизвестно") if difficulty else "—"

    text = (
        f"🏁 <b>Сессия завершена!</b>\n\n"
        f"📚 Тема: {topic_name}\n"
        f"🎯 Уровень: {diff_name}\n\n"
        f"✅ Правильных ответов: <b>{score} из {total}</b>\n"
        f"📊 Точность: <b>{accuracy}%</b>\n"
        f"🔥 Лучшая серия: <b>{max_streak}</b>\n\n"
        f"{grade}"
    )

    await callback.message.edit_text(
        text,
        reply_markup=main_menu_keyboard(),
        parse_mode="HTML"
    )
    await callback.answer()


@dp.callback_query(F.data == "stats")
async def cb_stats(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "📊 <b>Статистика</b>\n\n"
        "Здесь будет твоя статистика по всем темам.\n"
        "Пока что статистика сохраняется только в рамках одной сессии.\n\n"
        "Начни тренировку, чтобы прокачать знания! 💪",
        reply_markup=main_menu_keyboard(),
        parse_mode="HTML"
    )
    await callback.answer()


# ─── Запуск ──────────────────────────────────────────────────────────────────

async def main():
    logger.info("Bot starting...")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
