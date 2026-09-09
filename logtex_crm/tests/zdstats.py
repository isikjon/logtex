# -*- coding: utf-8 -*-
import json
from logtex_crm.api.zadarma import _zadarma_api


def pbx(start="2026-07-24 00:00:00", end="2026-07-27 23:59:59"):
    """Статистика АТС Zadarma: как реально прошли входящие звонки."""
    try:
        r = _zadarma_api("GET", "/v1/statistics/pbx/",
                         {"start": start, "end": end, "version": 2})
    except Exception as e:
        print(f"  ошибка запроса: {str(e)[:200]}")
        return
    stats = r.get("stats") or []
    print(f"=== записей в статистике АТС: {len(stats)} ===")
    for s in stats[-14:]:
        print(f"  {s.get('callstart')} | {s.get('clid')} -> {s.get('destination')} "
              f"| {s.get('disposition')} | ждал={s.get('waitseconds')}с "
              f"| разговор={s.get('seconds')}с | тип={s.get('is_recorded')}")


def balance():
    try:
        r = _zadarma_api("GET", "/v1/info/balance/")
        print(f"  баланс Zadarma: {r.get('balance')} {r.get('currency')}")
    except Exception as e:
        print(f"  баланс недоступен: {str(e)[:120]}")


def sip_status():
    """Состояние SIP/переадресации — куда уходит входящий звонок."""
    for path in ["/v1/pbx/internal/", "/v1/sip/", "/v1/direct_numbers/"]:
        try:
            r = _zadarma_api("GET", path)
            print(f"  {path}: {json.dumps(r, ensure_ascii=False)[:400]}")
        except Exception as e:
            print(f"  {path}: {str(e)[:100]}")
