"""Сертификаты Минцифры для доступа к API MAX.

Сервер platform-api2.max.ru подписан «Russian Trusted Root CA», которого нет
в стандартном списке Python (certifi). Модуль:
  1. берёт сертификаты из папки certs/ (можно положить туда вручную);
  2. если их нет — один раз скачивает с официального сайта Госуслуг;
  3. склеивает их со стандартным списком certifi в data/ca-bundle.pem.
Возвращает путь к этому файлу — его передаём в requests (verify=...).
"""
import logging
import ssl
from pathlib import Path

import certifi
import requests
import urllib3

log = logging.getLogger("certs")

SOURCES = {
    "russian_trusted_root_ca.pem": [
        "https://gu-st.ru/content/lending/russian_trusted_root_ca_pem.crt",
        "https://gu-st.ru/content/Other/doc/russian_trusted_root_ca.cer",
    ],
    "russian_trusted_sub_ca.pem": [
        "https://gu-st.ru/content/lending/russian_trusted_sub_ca_pem.crt",
        "https://gu-st.ru/content/Other/doc/russian_trusted_sub_ca.cer",
    ],
}


def _to_pem(raw: bytes):
    if len(raw) < 200:  # пустой или битый файл
        return None
    if b"-----BEGIN CERTIFICATE-----" in raw:
        return raw.decode("ascii", "ignore").strip() + "\n"
    try:  # файл .cer в двоичном формате DER
        return ssl.DER_cert_to_PEM_cert(raw)
    except Exception:
        return None


def _download(urls):
    for url in urls:
        for verify in (True, False):
            try:
                if not verify:
                    urllib3.disable_warnings()
                r = requests.get(url, timeout=20, verify=verify)
                if r.status_code == 200:
                    pem = _to_pem(r.content)
                    if pem:
                        return pem
                break  # ответ получен, но не сертификат — пробуем следующий адрес
            except requests.exceptions.SSLError:
                continue  # пробуем без проверки (как curl -k в инструкции Сбера)
            except requests.RequestException as e:
                log.warning("Не удалось скачать %s: %s", url, e)
                break
    return None


def ensure_bundle(base_dir: Path) -> str:
    certs_dir = base_dir / "certs"
    certs_dir.mkdir(exist_ok=True)

    for name, urls in SOURCES.items():
        path = certs_dir / name
        if not path.exists() or not _to_pem(path.read_bytes()):
            pem = _download(urls)
            if pem:
                path.write_text(pem, encoding="ascii")
                log.info("Скачан сертификат %s", name)
            else:
                log.warning("Не удалось скачать %s — положите его в папку certs вручную", name)

    extra = []
    for p in sorted(certs_dir.iterdir()):
        if p.suffix.lower() in (".pem", ".crt", ".cer"):
            pem = _to_pem(p.read_bytes())
            if pem:
                extra.append(pem)

    bundle = base_dir / "data" / "ca-bundle.pem"
    bundle.parent.mkdir(exist_ok=True)
    bundle.write_text(Path(certifi.where()).read_text(encoding="utf-8") + "\n" + "\n".join(extra),
                      encoding="utf-8")
    log.info("Доверенные сертификаты: стандартные + %d из папки certs", len(extra))
    return str(bundle)
