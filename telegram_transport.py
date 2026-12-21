"""Telegram transport only. No signal generation, quote imports or configuration at import."""
import json
import os
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def telegram_payload(chat_id, message):
    payload = {'chat_id': chat_id, 'text': message}
    text, _, url = message.rpartition('\n')
    if (' · BULL · ' in text.split('\n')[0] or ' · BEAR · ' in text.split('\n')[0]) and url.startswith(('https://','http://')):
        payload.update(text=text, link_preview_options=json.dumps({'is_disabled': True}),
                       reply_markup=json.dumps({'inline_keyboard': [[{'text': 'Originalnyhet ↗', 'url': url}]]}))
    return payload


def telegram_send(message):
    token, chat_id = os.getenv('TELEGRAM_BOT_TOKEN'), os.getenv('TELEGRAM_CHAT_ID')
    if not token or not chat_id:
        raise RuntimeError('Telegram Secrets saknas')
    body = urlencode(telegram_payload(chat_id, message)).encode('utf-8')
    req = Request(f'https://api.telegram.org/bot{token}/sendMessage', data=body, method='POST')
    try:
        with urlopen(req, timeout=20) as response:
            result = json.load(response)
    except Exception:
        raise RuntimeError('Telegram kunde inte nås; kontrollera Secrets') from None
    if not result.get('ok'):
        raise RuntimeError('Telegram avvisade meddelandet')

