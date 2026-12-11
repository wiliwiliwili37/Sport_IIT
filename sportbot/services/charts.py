"""Графики (PNG) для отправки в MAX. Если matplotlib не установлен — текстовый график."""
import io
import logging
from datetime import datetime

log = logging.getLogger("charts")

try:
    import matplotlib
    matplotlib.use("Agg")  # без окна — рисуем сразу в файл
    import matplotlib.pyplot as plt
    import matplotlib.dates as mdates
    HAVE_MPL = True
except Exception:  # pragma: no cover — зависит от окружения
    HAVE_MPL = False

SPARK = "▁▂▃▄▅▆▇█"


def sparkline(values):
    if not values:
        return ""
    lo, hi = min(values), max(values)
    if hi == lo:
        return SPARK[3] * len(values)
    return "".join(SPARK[int((v - lo) / (hi - lo) * (len(SPARK) - 1))] for v in values)


def weight_chart(rows, goal_range=None, title="Динамика веса"):
    """rows — [{'weight': 70.5, 'ts': ISO}, ...]. Возвращает PNG (bytes) или None."""
    if not HAVE_MPL or len(rows) < 2:
        return None
    try:
        xs = [datetime.fromisoformat(r["ts"]) for r in rows]
        ys = [r["weight"] for r in rows]
        fig, ax = plt.subplots(figsize=(8, 4.2), dpi=110)
        fig.patch.set_facecolor("white")
        if goal_range:
            ax.axhspan(goal_range[0], goal_range[1], color="#2e7d32", alpha=0.08,
                       label=f"Здоровый вес {goal_range[0]}–{goal_range[1]} кг")
        ax.plot(xs, ys, color="#1565c0", linewidth=2.4, marker="o", markersize=5, label="Вес, кг")
        ax.annotate(f"{ys[-1]:g} кг", (xs[-1], ys[-1]), textcoords="offset points", xytext=(6, 6),
                    fontsize=10, color="#1565c0", fontweight="bold")
        pad = max(1.0, (max(ys) - min(ys)) * 0.25)
        ax.set_ylim(min(ys) - pad, max(ys) + pad)
        ax.set_title(title, fontsize=13, fontweight="bold", loc="left")
        ax.grid(True, alpha=0.25)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%d.%m"))
        fig.autofmt_xdate()
        ax.legend(loc="best", frameon=False, fontsize=9)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        plt.close(fig)
        return buf.getvalue()
    except Exception:
        log.exception("Не удалось построить график")
        return None


def workouts_chart(day_minutes, title="Минуты тренировок за 14 дней"):
    """day_minutes — [(date, minutes), ...] по порядку. PNG или None."""
    if not HAVE_MPL or not any(m for _, m in day_minutes):
        return None
    try:
        fig, ax = plt.subplots(figsize=(8, 3.8), dpi=110)
        labels = [d.strftime("%d.%m") for d, _ in day_minutes]
        vals = [m for _, m in day_minutes]
        ax.bar(labels, vals, color=["#ef6c00" if v else "#e0e0e0" for v in vals])
        ax.set_title(title, fontsize=13, fontweight="bold", loc="left")
        ax.set_ylabel("мин")
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        ax.grid(True, axis="y", alpha=0.25)
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=8)
        fig.tight_layout()
        buf = io.BytesIO()
        fig.savefig(buf, format="png")
        plt.close(fig)
        return buf.getvalue()
    except Exception:
        log.exception("Не удалось построить график")
        return None
