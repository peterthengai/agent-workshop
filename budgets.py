"""Single-room admission and usage accounting. No provider credentials or calls."""
import time
from evidence import require

DDL = [
    """CREATE TABLE pools(
        name TEXT PRIMARY KEY, owner TEXT, epoch INTEGER, deadline REAL,
        tokens INTEGER, micros INTEGER, parallel INTEGER, runs INTEGER,
        depth INTEGER, retries INTEGER, halted TEXT)""",
    """CREATE TABLE runs(
        ticket TEXT PRIMARY KEY REFERENCES reservations(ticket),
        pool TEXT REFERENCES pools(name), parent TEXT REFERENCES runs(ticket),
        retry TEXT UNIQUE REFERENCES runs(ticket), depth INTEGER,
        packet TEXT UNIQUE REFERENCES packets(id), used_tokens INTEGER, used_micros INTEGER)""",
    """CREATE VIEW ledger AS SELECT r.*,v.actor,v.tokens,v.micros,v.closed
        FROM runs r JOIN reservations v USING(ticket)"""
]


def commands(cmd, label):
    p = cmd.add_parser("pool", help="Enable managed admission and set a fixed group budget")
    p.add_argument("pool", type=label)
    for arg in ("tokens", "micros", "parallel", "runs", "depth", "retries", "seconds"):
        p.add_argument("--" + arg, required=True, type=int)
    cmd.add_parser("halt-pool").add_argument("pool", type=label)
    cmd.add_parser("pools")
    cmd.choices["issue"].add_argument("--ticket", type=label)
    p = cmd.add_parser("admit")
    p.add_argument("pool", type=label)
    p.add_argument("--parent", type=label)
    p.add_argument("--retry", type=label)
    for sub in (p, cmd.add_parser("settle")):
        sub.add_argument("ticket", type=label)
        sub.add_argument("--tokens", required=True, type=int)
        sub.add_argument("--micros", required=True, type=int)


def get(db, pool):
    row = db.execute("SELECT * FROM pools WHERE name=?", (pool,)).fetchone()
    require(row, "Unknown pool")
    return dict(row)


def status(db, pool):
    p = get(db, pool)
    usage = db.execute("""SELECT COUNT(*) admitted, COUNT(retry) retried,
        COUNT(*)-COUNT(closed) active, COALESCE(SUM(tokens),0) committed_tokens,
        COALESCE(SUM(micros),0) committed_micros, COALESCE(SUM(used_tokens),0) reported_tokens,
        COALESCE(SUM(used_micros),0) reported_micros FROM ledger WHERE pool=?""", (pool,)).fetchone()
    p.update(dict(usage))
    epoch, paused = db.execute("SELECT epoch,paused FROM policy").fetchone()
    reason = p["halted"]
    if paused or p["epoch"] != epoch:
        reason = reason or "interrupted"
    if time.time() >= p["deadline"]:
        reason = reason or "expired"
    p["blocked"] = reason
    p["alerts"] = ([reason] if reason else []) + [
        label for label, test in [
            ("parallel limit", p["active"] >= p["parallel"]),
            ("run limit", p["admitted"] >= p["runs"]),
            ("token limit", p["committed_tokens"] >= p["tokens"]),
            ("cost limit", p["committed_micros"] >= p["micros"]),
            ("retry limit", p["retried"] and p["retried"] >= p["retries"])
        ] if test]
    return p


def ticket(db, key):
    row = db.execute("SELECT * FROM ledger WHERE ticket=?", (key,)).fetchone()
    require(row, "Unknown managed ticket")
    return row


def lineage(db, parent, pool):
    depth = 0
    while parent:
        t = ticket(db, parent)
        require(t["pool"] == pool and not t["closed"] and depth < 32, "Inactive or invalid ancestor")
        depth += 1
        parent = t["parent"]
    return depth


def gate(db, a):
    managed = db.execute("SELECT 1 FROM pools LIMIT 1").fetchone()
    if a.command == "reserve":
        require(not managed, "Managed room requires admit")
    if a.command == "close":
        require(not db.execute("SELECT 1 FROM runs WHERE ticket=?", (a.ticket,)).fetchone(),
                "Managed run requires settlement")
    if a.command == "issue" and (managed or a.ticket):
        require(a.ticket, "Managed issue requires a fresh ticket")
        t = ticket(db, a.ticket)
        require(t["actor"] == a.actor and not t["closed"] and not t["packet"], "Unavailable ticket")
        require(not status(db, t["pool"])["blocked"], "Pool halted or expired")
        lineage(db, t["parent"], t["pool"])
        db.execute("UPDATE runs SET packet=? WHERE ticket=?", (a.packet, a.ticket))


def execute(db, a):
    import engine
    if a.command == "pool":
        s = engine.state(db)
        require(not s["paused"] and 0 < a.tokens <= s["tokens"] and 0 < a.micros <= s["micros"]
                and 1 <= a.parallel <= s["slots"] and 1 <= a.runs <= 10000
                and 0 <= a.depth <= 32 and 0 <= a.retries < a.runs and 1 <= a.seconds <= 2592000,
                "Invalid limits or room paused")
        db.execute("INSERT INTO pools VALUES(?,?,?,?,?,?,?,?,?,?,NULL)",
                   (a.pool, a.actor, s["epoch"], time.time() + a.seconds, a.tokens,
                    a.micros, a.parallel, a.runs, a.depth, a.retries))
    elif a.command == "halt-pool":
        require(get(db, a.pool)["owner"] == a.actor, "Pool owner required")
        db.execute("UPDATE pools SET halted=coalesce(halted,'manual stop') WHERE name=?", (a.pool,))
    elif a.command == "admit":
        p = status(db, a.pool)
        require(not p["blocked"] and p["active"] < p["parallel"] and p["admitted"] < p["runs"],
                "Pool stopped, expired or full")
        require(0 < a.tokens <= p["tokens"] - p["committed_tokens"]
                and 0 < a.micros <= p["micros"] - p["committed_micros"], "Pool budget exceeded")
        depth = lineage(db, a.parent, a.pool)
        require(depth <= p["depth"], "Depth exceeded")
        if a.retry:
            prev = ticket(db, a.retry)
            require(prev["closed"] and prev["pool"] == a.pool and prev["parent"] == a.parent
                    and p["retried"] < p["retries"], "Retry invalid or exhausted")
        elif depth == 0:
            require(not p["admitted"], "Only one root per pool")
        s = engine.capacity(db)
        require(a.tokens <= s["tokens"] - s["tokens_reserved"]
                and a.micros <= s["micros"] - s["micros_reserved"], "Room budget exceeded")
        db.execute("INSERT INTO reservations(ticket,actor,tokens,micros) VALUES(?,?,?,?)",
                   (a.ticket, a.actor, a.tokens, a.micros))
        db.execute("INSERT INTO runs(ticket,pool,parent,retry,depth) VALUES(?,?,?,?,?)",
                   (a.ticket, a.pool, a.parent, a.retry, depth))
    elif a.command == "settle":
        t = ticket(db, a.ticket)
        require(t["actor"] == a.actor and not t["closed"] and
                0 <= a.tokens <= 10**12 and 0 <= a.micros <= 10**12, "Invalid settlement")
        require(not db.execute("SELECT 1 FROM ledger WHERE parent=? AND closed IS NULL",
                               (a.ticket,)).fetchone(), "Settle descendants first")
        db.execute("UPDATE runs SET used_tokens=?,used_micros=? WHERE ticket=?",
                   (a.tokens, a.micros, a.ticket))
        db.execute("""UPDATE reservations SET closed=CURRENT_TIMESTAMP,
                   tokens=max(tokens,?),micros=max(micros,?) WHERE ticket=?""",
                   (a.tokens, a.micros, a.ticket))
        if a.tokens > t["tokens"] or a.micros > t["micros"]:
            db.execute("UPDATE pools SET halted='reservation exceeded' WHERE name=?", (t["pool"],))
        return status(db, t["pool"])
    return status(db, a.pool)
