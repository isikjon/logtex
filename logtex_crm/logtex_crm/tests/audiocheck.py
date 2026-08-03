# -*- coding: utf-8 -*-
"""Достаём запись «оборвавшегося» звонка и смотрим, есть ли в ней голос клиента."""
import wave
import audioop
import io

import requests
import frappe
from logtex_crm.api.retell import _retell_api


def analyze(call_id=None):
    if not call_id:
        row = frappe.get_all("CRM Call Log",
                             filters={"telephony_medium": "Retell", "type": "Incoming"},
                             fields=["retell_call_id", "duration"],
                             order_by="creation desc", limit=1)
        if not row:
            print("  входящих звонков нет")
            return
        call_id = row[0].retell_call_id
    c = _retell_api("GET", "/v2/get-call/" + call_id)
    url = c.get("recording_url")
    print(f"=== звонок {call_id} ===")
    print(f"  длительность = {(c.get('duration_ms') or 0)/1000:.1f}с")
    print(f"  причина      = {c.get('disconnection_reason')}")
    print(f"  многоканальная запись: {c.get('recording_multi_channel_url') and 'есть' or 'нет'}")
    if not url:
        print("  записи нет")
        return

    # многоканальная запись разделяет агента и клиента по каналам — она информативнее
    murl = c.get("recording_multi_channel_url")
    target = murl or url
    r = requests.get(target, timeout=60)
    data = r.content
    print(f"  скачано {len(data)} байт из {'многоканальной' if murl else 'обычной'} записи")

    try:
        w = wave.open(io.BytesIO(data))
    except Exception as e:
        print(f"  не WAV ({e}) — анализ по каналам недоступен")
        return
    ch, sw, fr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    print(f"  каналов={ch} частота={fr} длина={n/fr:.1f}с")
    frames = w.readframes(n)

    if ch == 2:
        a = audioop.tomono(frames, sw, 1, 0)
        b = audioop.tomono(frames, sw, 0, 1)
        print(f"  общая громкость: канал A = {audioop.rms(a, sw)}, "
              f"канал B = {audioop.rms(b, sw)}")
        step = fr * sw
        la = [audioop.rms(a[i:i + step], sw) for i in range(0, len(a) - step + 1, step)]
        lb = [audioop.rms(b[i:i + step], sw) for i in range(0, len(b) - step + 1, step)]
        print(f"  канал A по секундам: {la}")
        print(f"  канал B по секундам: {lb}")
        # Канал, где речь идёт с первой секунды и почти непрерывно, — это бот
        # (он произносит приветствие сразу). Второй канал — звонящий.
        speech = lambda lv: sum(1 for x in lv if x > 200)
        bot_ch, cli_ch, bot_lv, cli_lv = ("A", "B", la, lb) if speech(la) >= speech(lb) \
            else ("B", "A", lb, la)
        print(f"  бот = канал {bot_ch} (секунд со звуком {speech(bot_lv)}/{len(bot_lv)}), "
              f"звонящий = канал {cli_ch} (секунд со звуком {speech(cli_lv)}/{len(cli_lv)})")
        if speech(cli_lv) == 0:
            print("  ВЫВОД: со стороны звонящего РЕЧИ НЕТ — только фон. "
                  "Бот не услышал ответа и завершил звонок.")
        else:
            print("  ВЫВОД: речь звонящего в записи ЕСТЬ — аудиотракт исправен.")
    else:
        rms_all = audioop.rms(frames, sw)
        print(f"  общая громкость = {rms_all}")
        # разбиваем на секунды и смотрим, где есть звук
        step = fr * sw
        levels = []
        for i in range(0, len(frames) - step, step):
            levels.append(audioop.rms(frames[i:i + step], sw))
        print(f"  по секундам: {levels}")
