# -*- coding: utf-8 -*-
import json
import frappe


def check():
    for name in frappe.get_all("CRM Fields Layout", pluck="name"):
        raw = frappe.db.get_value("CRM Fields Layout", name, "layout")
        if not raw:
            continue
        try:
            tabs = json.loads(raw)
        except Exception as e:
            print(f"  {name}: битый JSON {e}")
            continue
        if not isinstance(tabs, list):
            continue
        shapes = []
        broken = 0
        for i, t in enumerate(tabs):
            if not isinstance(t, dict):
                shapes.append(f"[{i}]не-dict")
                continue
            if "sections" in t:
                shapes.append(f"[{i}]tab")
            elif "columns" in t:
                shapes.append(f"[{i}]section")
                broken += 1
            else:
                shapes.append(f"[{i}]?")
                broken += 1
        has_tabs = any("sections" in t for t in tabs if isinstance(t, dict))
        # именно этот случай роняет get_fields_layout
        danger = has_tabs and broken > 0
        mark = "  ⛔ ЛОМАЕТ ФОРМУ" if danger else ""
        print(f"  {name}: {', '.join(shapes)}{mark}")
