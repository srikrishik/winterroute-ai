"""Route, departure and one-trip fleet planning against a fixed weather snapshot."""

from collections import defaultdict
from datetime import datetime, timedelta
from time import perf_counter

from app.engines.eta import evaluate_route

PRIORITY = {"high": 5, "medium": 3, "low": 1}
SOLVER_BUDGET_S = 2.0


def elapsed_at(timestamp, start):
    return round((datetime.fromisoformat(timestamp) - start).total_seconds())


def candidate_departures(start, available_min, window_min, interval_min, *, not_before=None):
    first = max(start + timedelta(minutes=available_min), not_before or start)
    if first > start + timedelta(minutes=window_min):
        return []
    regular = (start + timedelta(minutes=offset) for offset in range(0, window_min + 1, interval_min))
    return sorted({first, *(timestamp for timestamp in regular if timestamp >= first)})


def route_options(request, routes, vehicles, shipments, lookup, blocked, *, not_before=None):
    if len(routes) > 6 or len(vehicles) > 12 or len(shipments) > 32:
        raise ValueError("Planning supports at most six routes, twelve vehicles and 32 shipments per run")
    per_vehicle, evaluated = {}, {}
    start = request.planning_start
    for vehicle in sorted(vehicles, key=lambda v: v["id"]):
        options = []
        departures = candidate_departures(start, vehicle["available_after_min"],
                                         request.window_minutes, request.interval_minutes, not_before=not_before)
        for depart in departures:
            for route in routes:
                route_id = route["route_id"]
                key = route_id, depart
                if key not in evaluated:
                    result = evaluate_route(route, depart, lookup, request.rules)
                    active = route_id not in blocked
                    allowed = active and result["arrival_utc"] is not None and (
                        request.allow_review or not result["review_required"]
                    )
                    waiting = (depart - start).total_seconds()
                    evaluated[key] = {
                        **result, "waiting_s": waiting,
                        "elapsed_s": None if result["travel_s"] is None else waiting + result["travel_s"],
                        "eligible": allowed, "operational_restriction": None if active else "route_closed",
                    }
                options.append(evaluated[key])
        per_vehicle[vehicle["id"]] = options
    return per_vehicle


def lateness(option, shipment, start):
    if option["arrival_utc"] is None:
        return None
    return max(0, elapsed_at(option["arrival_utc"], start) - shipment["delivery_target_min"] * 60)


def meets_deadline(option, shipment, start):
    deadline = shipment.get("delivery_deadline_min")
    arrival = option["arrival_utc"]
    return deadline is None or (arrival is not None and
                                datetime.fromisoformat(arrival) <= start + timedelta(minutes=deadline))


def compare_options(options, shipments, start):
    def key(option):
        missed_deadlines = sum(PRIORITY[s["priority"]] for s in shipments if not meets_deadline(option, s, start))
        total = sum(PRIORITY[s["priority"]] * (lateness(option, s, start) or 0) for s in shipments)
        e = option["exposure"]
        return (not option["eligible"], missed_deadlines, option["review_required"], total,
                e["severe_s"], e["high_s"], e["adverse_s"], option["elapsed_s"] or float("inf"),
                option["distance_m"], option["departure_utc"], option["route_id"])

    return sorted(options, key=key)


def trip(vehicle, option, shipments):
    return {**option, "vehicle_id": vehicle["id"], "capacity_kg": vehicle["capacity_kg"],
            "shipment_ids": sorted(s["id"] for s in shipments),
            "load_kg": sum(s["weight_kg"] for s in shipments)}


def exposure_cost_s(option):
    e = option["exposure"]
    return round(e["adverse_s"] + e["high_s"] + 3 * e["severe_s"] + e["unknown_traversal_s"])


def nondominated(options):
    """Skip inferior duplicates in the solver while retaining them in comparisons."""
    frontier = []
    for option in options:
        if not option["eligible"]:
            continue
        score = (int(option["review_required"]), datetime.fromisoformat(option["arrival_utc"]),
                 exposure_cost_s(option), round(option["elapsed_s"]), round(option["distance_m"]))
        if any(all(a <= b for a, b in zip(other, score)) for other, _ in frontier):
            continue
        frontier = [(other, saved) for other, saved in frontier
                    if not all(a <= b for a, b in zip(score, other))]
        frontier.append((score, option))
    return [option for _, option in frontier]


def baseline(vehicles, shipments, per_vehicle, routes, start, locked=()):
    beginning = perf_counter()
    capacity, selected, choices = {}, defaultdict(list), {}
    locked_vehicles = {t["vehicle_id"] for t in locked}
    locked_shipments = {sid for t in locked for sid in t["shipment_ids"]}
    route_id = min(routes, key=lambda r: (r["duration_s"], r["route_id"]))["route_id"]
    for vehicle in vehicles:
        vid = vehicle["id"]
        if vid in locked_vehicles:
            continue
        earliest = next((o for o in per_vehicle[vid] if o["route_id"] == route_id), None)
        option = earliest if earliest and earliest["eligible"] else None
        if option:
            capacity[vid], choices[vid] = vehicle["capacity_kg"], option
    for s in sorted(shipments, key=lambda s: (-PRIORITY[s["priority"]], s["id"])):
        if s["id"] in locked_shipments:
            continue
        for vid in sorted(capacity):
            if s["weight_kg"] <= capacity[vid] and meets_deadline(choices[vid], s, start):
                capacity[vid] -= s["weight_kg"]
                selected[vid].append(s)
                break
    trips = [*locked, *(trip(v, choices[v["id"]], selected[v["id"]])
                         for v in vehicles if selected[v["id"]])]
    return {"trips": trips, "status": "conventional", "compute_s": perf_counter() - beginning}


def optimize(vehicles, shipments, per_vehicle, start, locked=(), *, budget_s=SOLVER_BUDGET_S):
    if budget_s <= 0:
        return {"status": "UNKNOWN", "trips": list(locked), "objective_values": {}, "compute_s": 0}
    beginning = perf_counter()
    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    locked_vehicles = {t["vehicle_id"] for t in locked}
    locked_shipments = {sid for t in locked for sid in t["shipment_ids"]}
    vehicles = [v for v in sorted(vehicles, key=lambda v: v["id"]) if v["id"] not in locked_vehicles]
    shipments = [s for s in sorted(shipments, key=lambda s: s["id"]) if s["id"] not in locked_shipments]
    by_shipment, trip_choices, assignment = defaultdict(list), [], []
    review_cost, late_cost, exposure_cost, elapsed_cost, distance_cost, tie = [], [], [], [], [], []
    for vehicle in vehicles:
        choices = []
        for option in nondominated(per_vehicle[vehicle["id"]]):
            active = model.new_bool_var(f"trip_{len(trip_choices)}")
            local = []
            for s in shipments:
                if s["weight_kg"] > vehicle["capacity_kg"] or not meets_deadline(option, s, start):
                    continue
                selected = model.new_bool_var(f"assign_{len(assignment)}")
                by_shipment[s["id"]].append(selected)
                local.append((s, selected))
                assignment.append(selected)
                model.add(selected <= active)
                late_cost.append(PRIORITY[s["priority"]] * lateness(option, s, start) * selected)
            if not local:
                model.add(active == 0)
            else:
                model.add(sum(selected for _, selected in local) >= active)
                model.add(sum(s["weight_kg"] * selected for s, selected in local) <= vehicle["capacity_kg"] * active)
            review_cost.append(int(option["review_required"]) * active)
            exposure_cost.append(exposure_cost_s(option) * active)
            elapsed_cost.append(round(option["elapsed_s"]) * active)
            distance_cost.append(round(option["distance_m"]) * active)
            choices.append(active)
            trip_choices.append((vehicle, option, active, local))
            tie.append(len(trip_choices) * active)
        if choices:
            model.add_at_most_one(choices)
    unassigned = []
    for s in shipments:
        vars_for_s = by_shipment[s["id"]]
        missed = model.new_bool_var(f"unassigned_{s['id']}")
        model.add(sum(vars_for_s) + missed == 1)
        unassigned.append(PRIORITY[s["priority"]] * missed)

    # Eligibility and review are decided before solving. Among options explicitly
    # admitted for review, service priorities precede the count of flagged trips.
    stages = {
        "priority_weighted_unassigned": sum(unassigned),
        "priority_weighted_lateness_s": sum(late_cost), "review_trip_count": sum(review_cost),
        "weighted_weather_exposure_s": sum(exposure_cost), "elapsed_s": sum(elapsed_cost),
        "distance_m": sum(distance_cost), "stable_option_rank_sum": sum(tie),
    }
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.random_seed = 0
    status, chosen, objectives, proven = "UNKNOWN", list(locked), {}, []
    deadline = perf_counter() + budget_s
    for metric, expression in stages.items():
        remaining = deadline - perf_counter()
        if remaining <= 0:
            status = "FEASIBLE" if objectives else status
            break
        model.minimize(expression)
        solver.parameters.max_time_in_seconds = remaining
        code = solver.solve(model)
        if code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            status = "FEASIBLE" if objectives and code == cp_model.UNKNOWN else solver.status_name(code)
            break
        chosen = [*locked, *(trip(v, o, [s for s, var in items if solver.boolean_value(var)])
                             for v, o, active, items in trip_choices if solver.boolean_value(active))]
        objectives = {name: int(solver.value(expr)) for name, expr in stages.items()}
        status = "OPTIMAL" if code == cp_model.OPTIMAL else "FEASIBLE"
        if code != cp_model.OPTIMAL:
            break
        proven.append(metric)
        model.add(expression == objectives[metric])
    return {"status": status, "trips": chosen, "objective_values": objectives, "proven_objectives": proven,
            "solve_budget_s": budget_s, "compute_s": perf_counter() - beginning}


def metrics(plan, vehicles, shipments, start):
    desired = {s["id"]: s for s in shipments}
    trips = plan["trips"]
    assigned, missed, unknown_arrivals, missed_deadlines = set(), [], [], []
    exposure = defaultdict(float)
    on_time, late, weighted_late = 0, 0, 0
    for t in trips:
        for key, value in t["exposure"].items():
            exposure[key] += value
        for sid in t["shipment_ids"]:
            if sid not in desired:
                continue
            assigned.add(sid)
            seconds = lateness(t, desired[sid], start)
            if seconds is None:
                unknown_arrivals.append(sid)
            else:
                deadline_met = meets_deadline(t, desired[sid], start)
                if not deadline_met:
                    missed_deadlines.append(sid)
                if seconds:
                    late += seconds
                    weighted_late += seconds * PRIORITY[desired[sid]["priority"]]
                    missed.append({"id": sid, "lateness_s": seconds})
                elif deadline_met:
                    on_time += 1
    capacity = sum(v["capacity_kg"] for v in vehicles)
    load = sum(desired[sid]["weight_kg"] for sid in assigned)
    return {
        "vehicle_travel_s": sum(t["travel_s"] for t in trips) if all(t["travel_s"] is not None for t in trips) else None,
        "vehicle_elapsed_s": sum(t["elapsed_s"] for t in trips) if all(t["elapsed_s"] is not None for t in trips) else None,
        "on_time": on_time, "requested": len(desired), "on_time_fraction": on_time / len(desired) if desired else None,
        "lateness_s": late, "weighted_lateness_s": weighted_late, "missed_targets": missed,
        "missed_deadlines": sorted(missed_deadlines),
        "unassigned": sorted(desired.keys() - assigned), "assigned": len(assigned), "unknown_arrivals": unknown_arrivals,
        "load_kg": load, "fleet_capacity_kg": capacity, "utilization": load / capacity if capacity else None,
        "distance_m": sum(t["distance_m"] for t in trips), "exposure": dict(exposure),
        "compute_s": plan["compute_s"],
    }


def differences(before, after):
    def delta(a, b):
        return {"absolute": None, "percent": None} if a is None or b is None else {
            "absolute": b - a, "percent": (b - a) * 100 / a if a else None,
        }

    fields = ("vehicle_travel_s", "vehicle_elapsed_s", "on_time", "lateness_s", "weighted_lateness_s",
              "load_kg", "utilization", "distance_m", "assigned", "compute_s")
    return {name: delta(before[name], after[name]) for name in fields} | {
        "unassigned_count": delta(len(before["unassigned"]), len(after["unassigned"])),
        "missed_deadlines": delta(len(before.get("missed_deadlines", [])), len(after.get("missed_deadlines", []))),
        "exposure": {name: delta(before["exposure"].get(name, 0), after["exposure"].get(name, 0))
                     for name in sorted(before["exposure"].keys() | after["exposure"].keys())},
    }
