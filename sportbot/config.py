"""Настройки бота: читаются из файла .env и переменных окружения."""
import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env(path: Path):
    """Простой разбор .env: строки вида КЛЮЧ=значение, # — комментарий."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def _ids(value):
    out = set()
    for part in (value or "").replace(";", ",").split(","):
        part = part.strip()
        if part.isdigit():
            out.add(int(part))
    return out


@dataclass
class Config:
    token: str
    api_url: str = "https://platform-api2.max.ru"
    ca_bundle: str = ""
    admin_ids: set = field(default_factory=set)
    admin_password: str = ""
    tz_offset_hours: int = 3
    data_dir: Path = BASE_DIR / "data"
    images_dir: Path = BASE_DIR / "images"
    log_level: str = "INFO"

    @property
    def tz(self):
        return timezone(timedelta(hours=self.tz_offset_hours), name=f"UTC+{self.tz_offset_hours}")

    @property
    def db_path(self):
        return self.data_dir / "sportbot.db"

    @classmethod
    def from_env(cls):
        load_env(BASE_DIR / ".env")
        data_dir = Path(os.environ.get("DATA_DIR") or (BASE_DIR / "data"))
        return cls(
            token=os.environ.get("MAX_BOT_TOKEN", "").strip(),
            api_url=os.environ.get("MAX_API_URL", "https://platform-api2.max.ru").strip(),
            ca_bundle=os.environ.get("MAX_CA_BUNDLE", "").strip(),
            admin_ids=_ids(os.environ.get("ADMIN_IDS")),
            admin_password=os.environ.get("ADMIN_PASSWORD", "").strip(),
            tz_offset_hours=int(os.environ.get("TZ_OFFSET_HOURS", "3") or 3),
            data_dir=data_dir,
            log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        )
