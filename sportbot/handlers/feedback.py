"""Обратная связь: сообщение пользователя сохраняется и пересылается администраторам."""
from .. import keyboards as K
from ..router import router
from .base import clean


def start(ctx):
    ctx.set_state("fb:text")
    ctx.reply("✉️ Напиши одним сообщением вопрос, идею или замечание — я передам организаторам.",
              K.cancel("fb:cancel"))


@router.callback("fb")
def cb_fb(ctx, args):
    if args and args[0] == "cancel":
        ctx.clear_state()
        ctx.menu("Отменено. Главное меню 👇")
    else:
        start(ctx)


@router.state("fb:text")
def st_fb(ctx):
    text = clean(ctx.text, 2000)
    if len(text) < 3:
        ctx.reply("⚠️ Сообщение слишком короткое. Напиши подробнее или нажми «Отмена».", K.cancel("fb:cancel"))
        return
    ctx.clear_state()
    ctx.db.add_feedback(ctx.uid, text)
    who = ctx.name or "Без имени"
    for a in ctx.db.admins():
        ctx.app.send({"user_id": a["user_id"]}, f"📨 **Новый отзыв** от {who} (id {ctx.uid}):\n\n{text}")
    ctx.reply("🙏 Спасибо! Сообщение передано организаторам.", K.main_menu(ctx.is_admin))
