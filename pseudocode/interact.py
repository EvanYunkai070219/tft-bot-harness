# pseudocode, not runnable

SLOT = {"shop": [...], "bench": [...], "board": [...]}   # screen coords per slot, measured once


def read_state():
    img = wait_until_stable(screenshot)
    s = State(scene=classify_scene(img))
    s.gold, s.level, s.hp, s.timer = ocr_numbers(crop(img, HUD))
    s.shop = ocr_card_names(crop(img, SHOP))
    s.bench, s.board = ledger.bench, ledger.board
    if ledger.gold != s.gold:              # ledger drifted
        s = vlm_read_full_screen(img)
        ledger.sync(s)
    return s


def do(action):
    match action:
        case buy(slot):      click(SLOT["shop"][slot])
        case refresh():      click(BTN_REFRESH)
        case buy_xp():       click(BTN_XP)
        case move(src, dst): drag(SLOT[src], SLOT[dst])
        case sell(unit):     drag(SLOT[unit], SELL_AREA)


def execute(order):
    s = read_state()
    while s.level < order.level_to and s.gold - 4 >= order.gold_floor:
        s = act(buy_xp())
    refreshed = 0
    while s.timer > 1.5:
        for slot, unit in enumerate(s.shop):
            if (unit in order.wanted and has_room(s, unit)
                    and s.gold - cost(unit) >= order.gold_floor):
                s = act(buy(slot))
        if s.gold - 2 < order.gold_floor or refreshed == order.max_refresh:
            break
        s = act(refresh())
        refreshed += 1
    field_strongest(s)
