"""Avisos por Telegram (mismo bot y chat que Robady). Claves: TELEGRAM_TOKEN y TELEGRAM_CHAT_ID (secrets)."""
import os, urllib.parse, urllib.request


def configurado() -> bool:
    return bool(os.environ.get("TELEGRAM_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def mensaje(texto: str, silencioso: bool = False) -> None:
    if not configurado():
        return
    url = f"https://api.telegram.org/bot{os.environ['TELEGRAM_TOKEN']}/sendMessage"
    datos = urllib.parse.urlencode({"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": texto[:4000], "parse_mode": "HTML",
                                    "disable_web_page_preview": "true",
                                    "disable_notification": "true" if silencioso else "false"}).encode()
    try:
        urllib.request.urlopen(urllib.request.Request(url, data=datos), timeout=30).read()
    except Exception as e:                       # nunca imprimir la URL: lleva el token
        print("Telegram: no pude mandar el aviso:", type(e).__name__)
