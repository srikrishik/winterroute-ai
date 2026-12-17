"""A deterministic native-runtime check only. No dispatch logic."""


def solve_probe():
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    x = model.new_int_var(0, 4, "x")
    y = model.new_int_var(0, 4, "y")
    model.add(x + y <= 5)
    model.maximize(3 * x + 2 * y)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 5
    status = solver.solve(model)
    if status != cp_model.OPTIMAL or (solver.value(x), solver.value(y), solver.objective_value) != (4, 1, 14):
        raise RuntimeError("CP-SAT did not return the expected optimum")
    return {"status": solver.status_name(status), "x": solver.value(x),
            "y": solver.value(y), "objective": solver.objective_value}
