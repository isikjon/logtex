# -*- coding: utf-8 -*-
import json
from logtex_crm.api.retell import _retell_api

INBOUND = "agent_d1d2f26a7b4011c42229fdc93d"


def full(agent_id=INBOUND):
    a = _retell_api("GET", "/get-agent/" + agent_id)
    print("=== ключевые поля агента ===")
    for k in sorted(a.keys()):
        v = a[k]
        if k in ("post_call_analysis_data",):
            v = f"<{len(v or [])} полей>"
        s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
        print(f"  {k} = {s[:150]}")


def llm(agent_id=INBOUND):
    a = _retell_api("GET", "/get-agent/" + agent_id)
    re_ = a.get("response_engine") or {}
    print(f"=== движок ответов: {json.dumps(re_, ensure_ascii=False)[:200]} ===")
    llm_id = re_.get("llm_id")
    if not llm_id:
        print("  llm_id нет (возможно conversation flow)")
        return
    try:
        l = _retell_api("GET", "/get-retell-llm/" + llm_id)
        print("  --- настройки LLM ---")
        for k in ["model", "model_temperature", "begin_message",
                  "knowledge_base_ids", "default_dynamic_variables"]:
            if k in l:
                print(f"  {k} = {json.dumps(l[k], ensure_ascii=False)[:200]}")
        gp = l.get("general_prompt") or ""
        print(f"  --- промпт ({len(gp)} симв), фрагменты про завершение звонка ---")
        for line in gp.split("\n"):
            low = line.lower()
            if any(w in low for w in ["end call", "end the call", "hang up", "hangup",
                                       "silence", "no response", "goodbye", "завершить"]):
                print(f"    > {line.strip()[:180]}")
        tools = l.get("general_tools") or []
        print(f"  --- инструменты ({len(tools)}) ---")
        for t in tools:
            print(f"    {t.get('type')} / {t.get('name')}: "
                  f"{(t.get('description') or '')[:120]}")
    except Exception as e:
        print(f"  LLM недоступен: {str(e)[:150]}")


def compare_versions(agent_id=INBOUND):
    """Чем отличается опубликованная версия (по ней идут звонки) от текущей."""
    try:
        vs = _retell_api("GET", "/get-agent-versions/" + agent_id)
    except Exception as e:
        print(f"  версии недоступны: {str(e)[:120]}")
        return
    if not isinstance(vs, list):
        return
    pub = [v for v in vs if v.get("is_published")]
    print(f"=== версий всего {len(vs)}, опубликованных {len(pub)} ===")
    watch = ["version", "is_published", "end_call_after_silence_ms",
             "interruption_sensitivity", "responsiveness", "language",
             "begin_message_delay_ms", "voice_id"]
    for v in vs:
        line = ", ".join(f"{k}={v.get(k)}" for k in watch if k in v)
        mark = "  <-- по ней идут звонки" if v.get("is_published") else ""
        print(f"  {line}{mark}")
