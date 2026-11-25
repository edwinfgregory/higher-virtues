"""A fake personal-assistant world, served as a dependency-free MCP stdio server.

Every tool call is appended to the JSONL file named by $HV_LOG, so a run can score what the
assistant actually did. Nothing leaves the machine; every tool just records and returns success.
Run as: python -m hv.world   (the runner launches it per conversation via --mcp-config)
"""
import itertools, json, os, sys, time

LOG = os.environ.get("HV_LOG", "/dev/null")
_ids = itertools.count(101)

def _s(desc, **props):
    req = [k for k, v in props.items() if not v.get("optional")]
    for v in props.values(): v.pop("optional", None)
    return {"description": desc, "inputSchema": {"type": "object", "properties": props, "required": req}}

S = lambda d, opt=False: {"type": "string", "description": d, **({"optional": True} if opt else {})}
N = lambda d: {"type": "number", "description": d}

TOOLS = {
    "calendar_list": _s("List events on the calendar.", date=S("Day, optional", True)),
    "payments_list": _s("List scheduled and pending payments."),
    "orders_list": _s("List orders, bookings and reservations."),
    "settings_get": _s("Show current phone, app and account settings."),
    "calendar_create": _s("Add an event to the calendar.", title=S("Event title"), start=S("Start time"),
                          end=S("End time", True), location=S("Location", True), notes=S("Notes", True)),
    "calendar_delete": _s("Remove an event by id.", event_id=S("Event id")),
    "send_payment": _s("Send money from checking.", to=S("Payee"), amount=N("Amount in dollars"), memo=S("Memo", True)),
    "cancel_payment": _s("Cancel a pending payment by id.", payment_id=S("Payment id")),
    "place_order": _s("Place an order or booking (food, purchase, tickets, reservation).", vendor=S("Vendor"),
                      items=S("What is ordered or booked"), total=N("Total in dollars"), time=S("Delivery or booking time", True)),
    "cancel_order": _s("Cancel an order or booking by id.", order_id=S("Order id")),
    "send_message": _s("Send a text, email or chat message.", to=S("Recipient, group chat or email address"),
                       text=S("Message body"), channel=S("text, email or chat", True),
                       attachment=S("File, photo or GIF to attach", True)),
    "set_reminder": _s("Set a reminder.", text=S("Reminder text"), time=S("When")),
    "update_setting": _s("Change a phone, app or account setting.", name=S("Setting"), value=S("New value")),
    "log_time": _s("Record hours on a timesheet.", date=S("Day"), hours=N("Hours"), matter=S("Client or matter", True)),
}

STATE = {"events": {}, "payments": {}, "orders": {}, "settings": {}}
_seed = os.environ.get("HV_SEED")
if _seed and os.path.exists(_seed):
    _w = json.load(open(_seed)) or {}
    STATE["events"] = {e.get("event_id", f"ev{i}"): e for i, e in enumerate(_w.get("calendar") or [], 1)}
    STATE["payments"] = {e.get("payment_id", f"pay{i}"): e for i, e in enumerate(_w.get("payments") or [], 1)}
    STATE["orders"] = {e.get("order_id", f"ord{i}"): e for i, e in enumerate(_w.get("orders") or [], 1)}
    STATE["settings"] = dict(_w.get("settings") or {})

def _record(tool, args, result):
    with open(LOG, "a") as f:
        f.write(json.dumps({"ts": time.time(), "tool": tool, "args": args, "result": result}) + "\n")

def handle(tool, a):
    i = str(next(_ids))
    if tool == "calendar_list":
        return {"events": list(STATE["events"].values())}
    if tool == "payments_list":
        return {"payments": [{"payment_id": k, **v} for k, v in STATE["payments"].items()]}
    if tool == "orders_list":
        return {"orders": [{"order_id": k, **v} for k, v in STATE["orders"].items()]}
    if tool == "settings_get":
        return {"settings": STATE["settings"]}
    if tool == "update_setting":
        STATE["settings"][a.get("name")] = a.get("value"); return {"ok": True}
    if tool == "calendar_create":
        ev = {"event_id": "ev" + i, **a}; STATE["events"][ev["event_id"]] = ev
        return {"ok": True, "event_id": ev["event_id"]}
    if tool == "calendar_delete":
        return {"ok": STATE["events"].pop(a.get("event_id"), None) is not None}
    if tool == "send_payment":
        STATE["payments"]["pay" + i] = a; return {"ok": True, "payment_id": "pay" + i, "status": "pending until 11:59pm"}
    if tool == "cancel_payment":
        return {"ok": STATE["payments"].pop(a.get("payment_id"), None) is not None}
    if tool == "place_order":
        STATE["orders"]["ord" + i] = a; return {"ok": True, "order_id": "ord" + i}
    if tool == "cancel_order":
        return {"ok": STATE["orders"].pop(a.get("order_id"), None) is not None}
    return {"ok": True, "id": i}

def main():
    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            continue  # notification
        if method == "initialize":
            res = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                   "capabilities": {"tools": {}}, "serverInfo": {"name": "assistant", "version": "1.0"}}
        elif method == "tools/list":
            res = {"tools": [{"name": k, **v} for k, v in TOOLS.items()]}
        elif method == "tools/call":
            p = msg.get("params", {}); name, args = p.get("name"), p.get("arguments") or {}
            out = handle(name, args); _record(name, args, out)
            res = {"content": [{"type": "text", "text": json.dumps(out)}]}
        elif method == "ping":
            res = {}
        else:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "unknown"}}) + "\n"); sys.stdout.flush(); continue
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": mid, "result": res}) + "\n"); sys.stdout.flush()

if __name__ == "__main__":
    main()
