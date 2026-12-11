"""Спортивная викторина с рейтингом участников."""
import random

from .. import keyboards as K
from .. import texts
from ..router import router


def menu(ctx):
    best = ctx.db.scalar("SELECT MAX(score) FROM quiz_results WHERE user_id=?", (ctx.uid,))
    extra = f"\nТвой лучший результат: {best} из {texts.QUIZ_LENGTH}" if best is not None else ""
    ctx.reply(f"🧠 **Спортивная викторина**\n{texts.QUIZ_LENGTH} вопросов о спорте и здоровье.{extra}",
              K.kb([K.btn("▶️ Начать", "quiz:start"), K.btn("🏆 Рейтинг", "quiz:top")], [K.BACK_MENU]))


def ask(ctx, data, prefix=""):
    i = data["i"]
    q_idx = data["qs"][i]
    question, options, _, _ = texts.QUIZ[q_idx]
    rows = [[K.btn(opt, f"quiz:a:{i}:{n}")] for n, opt in enumerate(options)]
    rows.append([K.btn("✖️ Закончить", "quiz:stop")])
    ctx.reply(f"{prefix}**Вопрос {i + 1} из {len(data['qs'])}**\n{question}", K.kb(*rows))


def start(ctx):
    qs = random.sample(range(len(texts.QUIZ)), min(texts.QUIZ_LENGTH, len(texts.QUIZ)))
    data = {"qs": qs, "i": 0, "score": 0}
    ctx.set_state("quiz:run", **data)
    ask(ctx, data)


def answer(ctx, i, choice):
    state, data = ctx.state
    if state != "quiz:run" or data.get("i") != i:
        ctx.notify("Этот вопрос уже позади")
        return
    _, options, correct, why = texts.QUIZ[data["qs"][i]]
    if choice == correct:
        data["score"] += 1
        verdict = f"✅ Верно! {why}\n\n"
    else:
        verdict = f"❌ Неверно. Правильный ответ: {options[correct]}.\n{why}\n\n"
    data["i"] += 1
    if data["i"] < len(data["qs"]):
        ctx.set_state("quiz:run", **data)
        ask(ctx, data, verdict)
        return
    ctx.clear_state()
    total = len(data["qs"])
    ctx.db.add_quiz_result(ctx.uid, data["score"], total)
    score = data["score"]
    medal = "🏆" if score == total else "🥈" if score >= total * 0.6 else "📚"
    ctx.reply(f"{verdict}{medal} **Результат: {score} из {total}**",
              K.kb([K.btn("🔁 Ещё раз", "quiz:start"), K.btn("🏆 Рейтинг", "quiz:top")], [K.BACK_MENU]))


def top(ctx):
    rows = ctx.db.quiz_top(10)
    if not rows:
        text = "🏆 Рейтинг пока пуст — будь первым!"
    else:
        medals = ["🥇", "🥈", "🥉"]
        lines = ["🏆 **Рейтинг викторины**\n"]
        for n, r in enumerate(rows):
            me = " ← ты" if r["user_id"] == ctx.uid else ""
            lines.append(f"{medals[n] if n < 3 else f'{n + 1}.'} {r['who']} — {r['best']} "
                         f"(игр: {r['games']}){me}")
        text = "\n".join(lines)
    ctx.reply(text, K.kb([K.btn("▶️ Играть", "quiz:start")], [K.BACK_MENU]))


@router.callback("quiz")
def cb_quiz(ctx, args):
    action = args[0] if args else ""
    if action == "start":
        start(ctx)
    elif action == "a" and len(args) == 3 and args[1].isdigit() and args[2].isdigit():
        answer(ctx, int(args[1]), int(args[2]))
    elif action == "top":
        top(ctx)
    elif action == "stop":
        ctx.clear_state()
        menu(ctx)
    else:
        menu(ctx)


@router.state("quiz:run")
def st_quiz(ctx):
    _, data = ctx.state
    ask(ctx, data, "Отвечай кнопками 👇\n\n")
