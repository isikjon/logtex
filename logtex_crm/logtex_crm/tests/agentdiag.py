# -*- coding: utf-8 -*-
import json
import frappe
from logtex_crm.api.retell import _retell_api

INBOUND_AGENT = "agent_d1d2f26a7b4011c42229fdc93d"

KEYS = [
    "agent_name", "version", "is_published", "language", "voice_id",
    "end_call_after_silence_ms", "max_call_duration_ms",
    "responsiveness", "interruption_sensitivity", "enable_backchannel",
    "begin_message_delay_ms", "ambient_sound", "voicemail_option",
    "normalize_for_speech", "last_modification_timestamp",
]


def show(agent_id=INBOUND_AGENT):
    a = _retell_api("GET", "/get-agent/" + agent_id)
    print(f"=== агент {agent_id} ===")
    for k in KEYS:
        if k in a:
            v = a[k]
            if k == "last_modification_timestamp":
                try:
                    v = frappe.utils.get_datetime(int(v) / 1000).strftime("%d.%m.%Y %H:%M")
                except Exception:
                    pass
            print(f"  {k} = {v}")
    print(f"  post_call_analysis_data: {len(a.get('post_call_analysis_data') or [])} полей")
    print(f"  webhook_url = {a.get('webhook_url')}")


def versions(agent_id=INBOUND_AGENT):
    try:
        vs = _retell_api("GET", "/get-agent-versions/" + agent_id)
        print(f"=== версии агента ({len(vs) if isinstance(vs, list) else '?'}) ===")
        for v in (vs if isinstance(vs, list) else [])[-6:]:
            ts = v.get("last_modification_timestamp")
            try:
                ts = frappe.utils.get_datetime(int(ts) / 1000).strftime("%d.%m %H:%M")
            except Exception:
                pass
            print(f"  v{v.get('version')} | published={v.get('is_published')} "
                  f"| silence={v.get('end_call_after_silence_ms')} | изменён {ts}")
    except Exception as e:
        print(f"  версии недоступны: {str(e)[:120]}")


def numbers():
    nums = _retell_api("GET", "/list-phone-numbers")
    print("=== номера и привязанные агенты ===")
    for n in (nums if isinstance(nums, list) else []):
        print(f"  {n.get('phone_number')} ({n.get('nickname')})")
        for kind in ("inbound_agents", "outbound_agents"):
            for a in (n.get(kind) or []):
                print(f"    {kind}: {a.get('agent_id')} версия={a.get('agent_version')}")


def recent_inbound(limit=8):
    """Все входящие за сегодня с причиной завершения."""
    print("=== входящие звонки: причины завершения ===")
    rows = frappe.get_all("CRM Call Log",
                          filters={"telephony_medium": "Retell", "type": "Incoming"},
                          fields=["retell_call_id", "duration", "creation"],
                          order_by="creation desc", limit=limit)
    for r in rows:
        if not r.retell_call_id:
            continue
        try:
            c = _retell_api("GET", "/v2/get-call/" + r.retell_call_id)
            has_user = "User:" in (c.get("transcript") or "")
            print(f"  {r.creation:%d.%m %H:%M} dur={r.duration:.0f}s "
                  f"reason={c.get('disconnection_reason')} "
                  f"речь_клиента={'ЕСТЬ' if has_user else 'НЕТ'}")
        except Exception as e:
            print(f"  {r.retell_call_id}: {str(e)[:80]}")
