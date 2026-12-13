# pseudocode, not runnable

def play_game():
    plan = GamePlan()                      # target comp, units still missing, who is contesting
    while not game_over():
        state = read_state()
        if state.scene != "planning":      # carousel / augment pick / combat
            handle_scene(state)
            continue

        order = planner.plan(state, plan)  # the only VLM call this round
        if not valid(order, state):        # unknown unit name, value out of range
            order = rule_planner(state)

        execute(order)
        plan.update(order, read_state())
        wait_for_combat()


def plan(state, game_plan):
    docs = retrieve(season_files, game_plan.target_comp)
    prompt = render(RULES, state, game_plan, docs)
    return parse_json(vlm(prompt))
