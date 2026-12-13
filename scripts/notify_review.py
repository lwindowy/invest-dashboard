"""Send only new, published research notices. Never log bot credentials."""
import json
import os
from pathlib import Path
import urllib.request


def send(items, token, chat, post=urllib.request.urlopen):
    if not (items and token and chat):
        return
    message = "새로 살펴볼 기업이 있습니다.\n" + "\n".join(
        f"{p['ticker']} · {p['reason'][:220]}\n반론 · {p['counter'][:160]}" for p in items[:3])
    message += "\nhttps://lwindowy.github.io/invest-dashboard/#home"
    request = urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage",
        data=json.dumps(dict(chat_id=chat,text=message)).encode(),headers={"Content-Type":"application/json"})
    with post(request, timeout=12) as response:
        if not json.load(response).get("ok"):
            raise ValueError("Telegram rejected notification")


if __name__ == "__main__":
    path = Path(os.environ["RUNNER_TEMP"]) / "new-reviews.json"
    if path.exists():
        try:
            send(json.loads(path.read_text()), os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID"))
        except Exception:
            raise SystemExit("Telegram 알림 실패. 봇 설정과 채팅 권한을 확인하세요.") from None
