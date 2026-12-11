"""Общие команды, главное меню, мотивация и разбор свободного текста."""
import random

from .. import keyboards as K
from .. import texts
from ..router import router
from ..services import nlp


@router.command("/start", "/menu")
def cmd_start(ctx, args):
    ctx.clear_state()
    name = ctx.user.get("name") or ctx.user.get("first_name")
    hello = texts.GREETING if not name else texts.GREETING.replace("Привет!", f"Привет, {name}!", 1)
    if not ctx.user.get("goal"):
        hello += "\n\n👤 Для начала заполни профиль — так советы будут точнее."
        ctx.reply(hello, K.kb([K.btn("📝 Заполнить профиль", "prof:all")],
                              *K.main_menu(ctx.is_admin)["payload"]["buttons"]))
        return
    ctx.reply(hello, K.main_menu(ctx.is_admin))


@router.command("/help")
def cmd_help(ctx, args):
    ctx.reply(texts.HELP, K.kb([K.BACK_MENU]))


@router.command("/cancel")
def cmd_cancel(ctx, args):
    ctx.clear_state()
    ctx.menu("Ввод отменён. Главное меню 👇")


@router.command("/myid")
def cmd_myid(ctx, args):
    ctx.reply(f"Твой ID в MAX: `{ctx.uid}`\nЕго можно указать в ADMIN_IDS, чтобы стать администратором.",
              K.kb([K.BACK_MENU]))


@router.callback("menu")
def cb_menu(ctx, args):
    ctx.clear_state()
    ctx.menu("Главное меню 👇")


@router.callback("cancel")
def cb_cancel(ctx, args):
    ctx.clear_state()
    ctx.menu("Отменено. Главное меню 👇")


@router.callback("help")
def cb_help(ctx, args):
    ctx.reply(texts.HELP, K.kb([K.BACK_MENU]))


def motivation(ctx):
    name = ctx.user.get("name") or ""
    phrase = random.choice(texts.MOTIVATION).format(name=f"{name}, " if name else "")
    # «{name}помни» → «Дима, помни» / «помни» (с большой буквы, если имени нет)
    if not name:
        phrase = phrase[:2] + phrase[2:3].upper() + phrase[3:]
    ctx.reply(phrase, K.kb([K.btn("🎲 Тренировка дня", "train:day"), K.btn("🔥 Ещё", "motiv")],
                           [K.BACK_MENU]))


@router.callback("motiv")
def cb_motiv(ctx, args):
    motivation(ctx)


def greeting(ctx):
    """Ответ на «привет» — как в ChatActivity: с напоминанием заполнить профиль."""
    name = ctx.user.get("name")
    if not name or not ctx.user.get("goal"):
        ctx.reply("Привет! 👋 Ты еще не заполнил профиль. Нажми «📝 Заполнить профиль» — это займёт минуту!",
                  K.kb([K.btn("📝 Заполнить профиль", "prof:all")], [K.BACK_MENU]))
    else:
        ctx.reply(f"Привет, {name}! 👋 Как настроение? Готов тренироваться?", K.main_menu(ctx.is_admin))


@router.text
def on_text(ctx):
    from . import (calculators, events, feedback, nutrition, profile, quiz, reminders, schedule,
                   trackers, training)
    if not ctx.text:
        ctx.reply("Я понимаю только текст 🙂 Попробуй кнопки ниже.", K.main_menu(ctx.is_admin))
        return
    intent, value = nlp.detect(ctx.text)
    ctx.db.log_action(ctx.uid, "text:" + intent)
    routes = {
        "greeting": greeting,
        "thanks": lambda c: c.reply("Всегда пожалуйста! 💪 Обращайся.", K.main_menu(c.is_admin)),
        "help": lambda c: cmd_help(c, []),
        "workout_day": training.workout_day,
        "training": training.program,
        "bmi": calculators.bmi,
        "nutrition": nutrition.norm,
        "water": trackers.water,
        "weight": trackers.weight,
        "pulse": calculators.pulse,
        "schedule": schedule.show,
        "events": events.show_list,
        "motivation": motivation,
        "quiz": quiz.menu,
        "profile": profile.show,
        "reminders": reminders.show,
        "feedback": feedback.start,
    }
    if intent == "log_weight":
        trackers.log_weight(ctx, value)
    elif intent == "log_water":
        trackers.add_water(ctx, value)
    elif intent in routes:
        routes[intent](ctx)
    else:
        ctx.reply(texts.UNKNOWN, K.main_menu(ctx.is_admin))
