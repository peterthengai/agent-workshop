"""Private point-in-time view. No listener, external dependencies or action buttons."""
from datetime import datetime, timezone
from html import escape
import json

import budgets
import harness


def snapshot(db):
    import aw
    import engine
    q = engine.select
    active = harness.installed(db)
    tasks = q(db, """SELECT t.id,t.title,t.owner,t.stage,t.held,t.claim IS NOT NULL claimed,
              t.consequential,EXISTS(SELECT 1 FROM suspended s WHERE s.id=t.id) suspended,
              group_concat(n.prerequisite) needs FROM tasks t LEFT JOIN needs n ON n.task=t.id
              GROUP BY t.id ORDER BY t.id DESC""")
    for t in tasks:
        t["state"] = ("held" if t["held"] else "suspended" if t["suspended"] else
                      "claimed" if t["claimed"] else t["stage"])
    approvals = [{"kind": "task", "item": r["id"], "state": r["state"]}
                 for r in tasks if r["stage"] in ("verified", "submitted", "uncertain") or r["held"]]
    if active:
        approvals += [{"kind": "lesson", "item": r["name"],
                       "state": r["decision"] if r["current"] else "outdated"}
                      for r in harness.proposals(db)]
    return dict(version=aw.VERSION, captured=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                room=engine.state(db), tasks=tasks, approvals=approvals,
                agents=q(db, "SELECT name,role,capability FROM agents ORDER BY name"),
                pools=[budgets.status(db, n) for n, in db.execute("SELECT name FROM pools")] if active else [],
                files=[dict(task=t, files=", ".join(json.loads(names))) for t, names in db.execute(
                    "SELECT l.task,l.names FROM file_leases l JOIN tasks t ON t.claim=l.claim AND t.id=l.task")]
                if active else [],
                runs=q(db, """SELECT ticket,actor,pool,parent,packet,tokens,micros,used_tokens,used_micros,
                       closed FROM ledger ORDER BY pool,depth""") if active else [],
                untrusted=True, authorized=False)


def render(db, html):
    data = snapshot(db)
    if not html:
        return data

    def fmt(v):
        return escape(str(v if v is not None else "-"))

    def table(key, title, columns):
        rows = data[key]
        s = f'<section><h2>{title} <small>{len(rows)}</small></h2>'
        if not rows:
            return s + '<p>No records</p></section>'
        cells = "".join(f'<th>{col.replace("_", " ")}</th>' for col in columns)
        s += f'<div><table><thead><tr>{cells}</tr></thead><tbody>'
        for row in rows:
            s += '<tr>' + ''.join('<td>' + fmt(row[k]) + '</td>' for k in columns) + '</tr>'
        return s + '</tbody></table></div></section>'

    room = data["room"]
    metrics = [("Admissions", "Paused" if room["paused"] else "Open"),
               ("Occupied slots", f'{room["occupied"]} / {room["slots"]}'),
               ("Tokens committed", f'{room["tokens_reserved"]:,}'),
               ("Cost committed (micros)", f'{room["micros_reserved"]:,}')]
    out = PAGE + f'<header>AGENT WORKSHOP &nbsp; / &nbsp; {fmt(data["version"])}</header>'
    out += f'<h1>Room overview</h1><p>Private snapshot &middot; {fmt(data["captured"])} UTC</p><aside>'
    out += "".join(f'<article>{k}<strong>{v}</strong></article>' for k, v in metrics)
    out += '</aside><label>Filter all tables <input type="search" placeholder="Task, actor or state"></label>'
    out += table("tasks", "Tasks", ["id", "title", "owner", "state", "needs"])
    out += table("approvals", "Reviews &amp; approvals", ["kind", "item", "state"])
    out += table("agents", "Registered agents", ["name", "role", "capability"])
    out += table("files", "Active file claims", ["task", "files"])
    out += table("pools", "Shared budgets", ["name", "owner", "active", "runs", "admitted",
                                             "micros", "committed_micros", "reported_micros", "alerts"])
    out += table("runs", "Runs", ["ticket", "actor", "pool", "parent", "packet", "tokens",
                                   "micros", "used_tokens", "used_micros", "closed"])
    return out + END


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline';
script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Workshop | Room overview</title>
<style>
*{box-sizing:border-box}body{max-width:1100px;margin:0 auto;padding:4vw 3vw;background:#f2f5f4;
color:#192c34;font:16px/1.5 system-ui}header,th,small{font:600 12px monospace;letter-spacing:.07em;
color:#176355;text-transform:uppercase}h1{font:500 clamp(32px,5vw,52px) Georgia;margin:20px 0 0}
p{color:#496269;margin:4px 0 18px}aside{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));
gap:8px}article{color:#cbede6;background:#143e43;padding:20px;border-radius:9px;font-size:13px}
strong{display:block;color:white;font-size:26px;margin-top:9px}label{display:block;margin:24px 0}
input{padding:10px;border-radius:6px;border:1px solid #adc3c4;font:inherit;max-width:100%}
section{background:white;border-radius:10px;padding:18px;margin-bottom:16px;border:1px solid #dae5e4}
div{overflow:auto}h2{margin:0 0 12px;font-size:19px}small{background:#ddf3ec;padding:3px 8px;border-radius:8px}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px}th,td{padding:10px;border-top:1px solid
#e0eae8;vertical-align:top}td{max-width:42ch;overflow-wrap:anywhere}tr:hover{background:#eff8f5}
</style><body>"""
END = """<p>Refresh by generating a new snapshot. Missing reports are unknown. Costs reflect local records only.</p>
<script>document.querySelector('input').addEventListener('input',e=>{
const q=e.target.value.toLowerCase().trim();
document.querySelectorAll('tbody tr').forEach(r=>r.hidden=!r.textContent.toLowerCase().includes(q))
})</script></body></html>"""
