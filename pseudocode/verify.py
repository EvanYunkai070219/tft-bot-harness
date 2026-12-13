# pseudocode, not runnable

EXPECTED = {
    "buy":     lambda a, b, slot, unit: b.gold == a.gold - cost(unit) and b.shop[slot] is None,
    "refresh": lambda a, b: b.gold == a.gold - 2,
    "buy_xp":  lambda a, b: b.gold == a.gold - 4,
    "move":    lambda a, b, src, dst: b[src] == a[dst] and b[dst] == a[src],
    "sell":    lambda a, b, loc: b[loc] is None and b.gold > a.gold,
}


def act(action):
    before = read_state()
    do(action)
    after = read_state()
    status = "ok"
    if not expected(action, before, after):
        sleep(0.3)
        after = read_state()                       # animation not finished?
        if expected(action, before, after):
            status = "fixed_by_reread"
        else:
            do(action)                             # click did not land?
            after = read_state()
            status = "fixed_by_retry" if expected(action, before, after) else "failed"
    if status == "failed":
        ledger.sync(after)                         # trust the screen
        fails.streak += 1
        if fails.streak >= 3:
            stop_this_round()
    else:
        fails.streak = 0
    log(action, before, after, status)
    return after


def classify_failure(entry):
    if entry.state != label(entry.screenshot):  return "perception"
    if not reasonable(entry.order, entry.state): return "planning"
    if entry.status == "failed":                 return "action"
    if entry.timer <= 0:                         return "timeout"
