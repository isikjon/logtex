# -*- coding: utf-8 -*-
import datetime
from logtex_crm.api.retell import _retell_api

INBOUND = "agent_d1d2f26a7b4011c42229fdc93d"


def ts(agent_id=INBOUND):
    vs = _retell_api("GET", "/get-agent-versions/" + agent_id)
    print("=== когда менялись версии агента (Haba In) ===")
    for v in (vs if isinstance(vs, list) else []):
        t = v.get("last_modification_timestamp")
        try:
            t = datetime.datetime.utcfromtimestamp(int(t) / 1000).strftime("%d.%m.%Y %H:%M UTC")
        except Exception:
            pass
        print(f"  v{v.get('version')} | published={v.get('is_published')} | {t}")


def silence(agent_id=INBOUND):
    a = _retell_api("GET", "/get-agent/" + agent_id)
    print("=== параметры тишины/чувствительности ===")
    for k in ["end_call_after_silence_ms", "max_call_duration_ms", "responsiveness",
              "interruption_sensitivity", "enable_backchannel", "begin_message_delay_ms",
              "reminder_trigger_ms", "reminder_max_count", "voicemail_option",
              "denoising_mode", "stt_mode", "vocab_specialization", "allow_user_dtmf"]:
        print(f"  {k} = {a.get(k, '(не задано → дефолт Retell)')}")
