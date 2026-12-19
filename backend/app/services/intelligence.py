"""Coordinate snapshot reads, simulation and planning without provider requests."""

from datetime import UTC, datetime, timedelta
from time import perf_counter

from app.engines.eta import evaluate_route
from app.engines.historical import nearby_history
from app.engines.planning import baseline, compare_options, differences, meets_deadline, metrics, optimize, route_options
from app.engines.scenarios import historical_weather, hypothetical, live_weather
from app.repositories.phase2 import MissingData
from app.repositories.logistics import LogisticsStore
from app.services.provider import json_key


class Intelligence:
    def __init__(self, store, version=None, *, now=None, session=None):
        self.store = store
        self.version = version or store.version()
        self.now = now or datetime.now(UTC)
        self.listing = self.get("routes")
        self.routes = [
            {**self.get(f"segments#{r['id']}"), "distance_m": r["distance_m"], "duration_s": r["duration_s"]}
            for r in self.listing["routes"]
        ]
        self.routes.sort(key=lambda route: (route["duration_s"], route["route_id"]))
        if not self.routes:
            raise MissingData("No prepared routes")
        self.logistics = LogisticsStore(store.table).load(session, self.version) if session else self.get("logistics")
        self.history = self.get("intelligence-history")
        self.forecast_times = []
        self.forecast_digest = None
        self.forecast_valid_until = None

    def get(self, key):
        return self.store.get(self.version, key)

    def context(self, segment, hour):
        return nearby_history(segment["weather_coordinate"], self.history["stations"], hour.hour)

    def hotspots(self, hour, winter=None):
        return {
            "hour_utc": hour, "winter": winter, "data_type": "historical_observed_and_spatially_inferred",
            "stations": [
                {"id": s["id"], "name": s["name"], "coordinate": s["coordinate"], **(
                    s["utc_hours"][str(hour)] if winter is None else s["winter_utc_hours"][winter][str(hour)]
                )}
                for s in self.history["stations"]
            ],
            "segments": [
                {"route_id": route["route_id"], "segment_id": segment["id"], "geometry": segment["geometry"],
                 **nearby_history(segment["weather_coordinate"], self.history["stations"], hour, winter)}
                for route in self.routes for segment in route["segments"]
            ],
            "attribution": self.history["attribution"],
        }

    def scenario(self, request):
        if request.mode == "historical":
            if request.planning_start.date().isoformat() != self.history["replay_day"]:
                raise ValueError("Select the prepared replay day for historical mode")
            lookup, blocked, logistics = historical_weather(self.history), set(), self.logistics
        elif request.mode == "hypothetical":
            lookup, blocked, logistics = hypothetical(request, self.routes, self.logistics)
        else:
            weather = self.forecast_records()
            lookup, blocked, logistics = live_weather(weather, self.now), set(), self.logistics
        routes = {r["route_id"] for r in self.routes}
        vehicles = {v["id"] for v in self.logistics["vehicles"]}
        if set(request.blocked_route_ids) - routes or set(request.unavailable_vehicle_ids) - vehicles:
            raise ValueError("Operational restriction names an unknown route or vehicle")
        logistics = {**logistics, "vehicles": [
            v for v in logistics["vehicles"] if v["id"] not in request.unavailable_vehicle_ids
        ]}
        return lookup, blocked | set(request.blocked_route_ids), logistics

    def forecast_records(self):
        ids = sorted({segment["weather_id"] for route in self.routes for segment in route["segments"]})
        names = [f"forecast#{key}" for key in ids]
        records = {}
        for i in range(0, len(names), 50):
            records.update(self.store.get_many(self.version, names[i:i + 50]))
        self.forecast_times = sorted({item["retrieved_at"] for item in records.values() if "retrieved_at" in item})
        expiries = [datetime.fromisoformat(item["retrieved_at"]) + timedelta(seconds=item["stale_limit_s"])
                    for item in records.values() if "retrieved_at" in item]
        self.forecast_valid_until = min(expiries).isoformat() if expiries else None
        self.forecast_digest = json_key({k: r.get("retrieved_at") for k, r in records.items()})
        return {k.partition("#")[2]: v for k, v in records.items()}

    def evaluate(self, request, *, run_solver=True, locked=(), previous=None, not_before=None):
        start_clock = perf_counter()
        lookup, blocked, logistics = self.scenario(request)
        start = request.planning_start
        vehicles, shipments = logistics["vehicles"], logistics["shipments"]
        if locked:
            reserved_ids = {t["vehicle_id"] for t in locked}
            reserved = [v for v in self.logistics["vehicles"] if v["id"] in reserved_ids]
            vehicles = sorted({v["id"]: v for v in [*vehicles, *reserved]}.values(), key=lambda v: v["id"])
        options = route_options(request, self.routes, vehicles, shipments, lookup, blocked, not_before=not_before)
        ranked = {vid: compare_options(values, shipments, start) for vid, values in options.items()}
        common = {
            "snapshot_version": self.version, "logistics_revision": self.logistics.get("revision", 0),
            "forecast_retrieved_at": self.forecast_times,
            "forecast_digest": self.forecast_digest,
            "forecast_valid_until": self.forecast_valid_until,
            "mode": request.mode, "scenario": request.scenario, "planning_start_utc": start.isoformat(),
            "data_type": "modeled", "routes_provenance": {k: v for k, v in self.listing.items() if k != "routes"},
            "operational_restrictions": {"closed_routes": sorted(blocked),
                                         "unavailable_vehicles": request.unavailable_vehicle_ids},
        }
        if not run_solver:
            for choices in ranked.values():
                if choices:
                    choices[0] = choices[0] | {"explanation": explain_route(choices[0], choices[1:])}
            return common | {"vehicle_options": ranked, "compute_s": perf_counter() - start_clock}
        old = baseline(vehicles, shipments, options, self.routes, start, locked)
        optimized = optimize(vehicles, shipments, options, start, locked)
        lookup_routes = {r["route_id"]: r for r in self.routes}
        by_shipment = {s["id"]: s for s in shipments}

        def price(trip, *, detail=False):
            return reprice(trip, lookup_routes, lookup, request, blocked, detail=detail, shipments=by_shipment)

        locked_ids = {t["vehicle_id"] for t in locked}
        maintained = [
            t if t["vehicle_id"] in locked_ids else price(t, detail=True)
            for t in optimized["trips"]
        ]
        optimized["trips"] = maintained

        old_metrics = metrics({**old, "trips": [price(t) for t in old["trips"]]}, vehicles, shipments, start) if locked else metrics(
            old, vehicles, shipments, start)
        current_plan = {**optimized, "trips": [
            price(t) if t["vehicle_id"] in locked_ids else t for t in maintained
        ]}
        new_metrics = metrics(current_plan, vehicles, shipments, start)
        result = common | {
            "baseline": {"plan": old, "metrics": old_metrics},
            "optimized": {"plan": optimized, "metrics": new_metrics},
            "review_required": any(t["review_required"] for t in current_plan["trips"]),
            "logistics_input": self.logistics,
            "differences": differences(old_metrics, new_metrics),
            "explanations": explain_plan(optimized, new_metrics, ranked, old_metrics, old, vehicles, shipments, start),
            "compute_s": perf_counter() - start_clock,
        }
        if previous is not None:
            old_trips = previous["optimized"]["plan"]["trips"]
            repriced = [price(t, detail=True) for t in old_trips]
            old_input = previous.get("logistics_input")
            if old_input is None:
                old_input = self.store.get(previous["snapshot_version"], "logistics")
            changes = changed_logistics(old_input, self.logistics)
            for trip in repriced:
                if trip["vehicle_id"] in changes["vehicles"] or set(trip["shipment_ids"]) & set(changes["shipments"]):
                    trip["operational_conflicts"].append("logistics_inputs_changed")
                if (not_before is not None and trip["vehicle_id"] not in locked_ids
                        and datetime.fromisoformat(trip["departure_utc"]) < self.now):
                    trip["operational_conflicts"].append("undispatched_departure_elapsed")
            # Use the same current fleet accounting for all plans. A missing
            # vehicle remains visible as an operational conflict in existing plans.
            current = metrics({"trips": repriced, "compute_s": 0}, vehicles, shipments, start)
            result["replanning"] = {
                "approved_snapshot_version": previous["snapshot_version"], "existing_under_new_snapshot": current,
                "comparison_basis": "Existing trips evaluated at their originally scheduled departure times",
                "differences": differences(current, new_metrics),
                "affected": affected(old_trips, repriced, maintained, lookup_routes, changes),
                "compute_s": perf_counter() - start_clock,
                "tradeoffs": explain_delta(current, new_metrics),
            }
        return result

    def route_risk(self, request, route_id):
        lookup, blocked, _ = self.scenario(request)
        route = next((r for r in self.routes if r["route_id"] == route_id), None)
        if route is None:
            raise MissingData("Route does not exist in this snapshot")
        return evaluate_route(route, request.planning_start, lookup, request.rules,
                              historical_context=self.context, detail=True) | {
            "snapshot_version": self.version, "mode": request.mode, "scenario": request.scenario,
            "operational_restriction": "route_closed" if route_id in blocked else None,
            "route_provenance": {k: v for k, v in self.listing.items() if k != "routes"},
        }

    def approval_review(self, request, trips, locked_shipments):
        """Reassess the exact proposed trips using the decision clock."""
        lookup, blocked, logistics = self.scenario(request)
        expiry = self.forecast_valid_until
        if not expiry or self.now > datetime.fromisoformat(expiry):
            raise ValueError("The proposal forecast has expired")
        routes = {r["route_id"]: r for r in self.routes}
        shipments = {s["id"]: s for s in logistics.get("shipments", [])}
        flags = []
        for trip in trips:
            committed = bool(locked_shipments & set(trip["shipment_ids"]))
            if not committed and datetime.fromisoformat(trip["departure_utc"]) < self.now:
                raise ValueError("A proposed departure has already passed")
            assessed = reprice(trip, routes, lookup, request, blocked, shipments=shipments)
            if not committed and "mandatory_deadline_missed" in assessed["operational_conflicts"]:
                raise ValueError("A proposed trip no longer meets a mandatory shipment deadline")
            if not committed and (assessed["arrival_utc"] is None or assessed["operational_conflicts"]):
                raise ValueError("A proposed trip is no longer eligible under the available forecast")
            if assessed["review_required"]:
                flags.append(trip["vehicle_id"])
        return flags


def reprice(existing, routes, lookup, request, blocked, *, detail=False, shipments=None):
    rid = existing["route_id"]
    depart = datetime.fromisoformat(existing["departure_utc"])
    waiting = max(0, (depart - request.planning_start).total_seconds())
    conflicts = []
    if rid in blocked:
        conflicts.append("route_closed")
    if existing["vehicle_id"] in request.unavailable_vehicle_ids:
        conflicts.append("vehicle_unavailable")
    if rid not in routes:
        return {**existing, "arrival_utc": None, "travel_s": None, "elapsed_s": None, "weather_delay_s": None,
                "incomplete_data": True, "eta_status": "incomplete", "review_required": True,
                "operational_conflicts": [*conflicts, "route_missing"], "exposure": {
                    "unknown_untraversed_baseline_s": existing["baseline_s"],
                }}
    result = evaluate_route(routes[rid], depart, lookup, request.rules, detail=detail)
    if result["arrival_utc"] is not None and shipments and any(
        not meets_deadline(result, shipments[sid], request.planning_start) for sid in existing["shipment_ids"]
        if sid in shipments
    ):
        conflicts.append("mandatory_deadline_missed")
    if detail:
        result["segment_summaries"] = {
            row["segment_id"]: {
                "entry_utc": row["entry_utc"], "exit_utc": row["exit_utc"],
                "intervals": [{"risk": interval["risk"], "visibility": interval["inputs"]["visibility"],
                               "hour_utc": interval["weather_hour_utc"], "review": interval["review"]}
                              for interval in row["intervals"]],
            }
            for row in result.pop("segments")
        }
    return {**existing, **result, "waiting_s": waiting,
            "elapsed_s": None if result["travel_s"] is None else waiting + result["travel_s"],
            "operational_conflicts": conflicts, "review_required": result["review_required"] or bool(conflicts)}


def changed_logistics(before, after):
    result = {}
    for category in ("vehicles", "shipments"):
        first = {row["id"]: row for row in before[category]}
        second = {row["id"]: row for row in after[category]}
        result[category] = sorted(key for key in first.keys() | second.keys() if first.get(key) != second.get(key))
    return result


def affected(original, reevaluated, proposed, routes, changed_inputs=None):
    changed_routes, changed_segments, affected_scope = set(), set(), set()
    changed_inputs = changed_inputs or {"vehicles": [], "shipments": []}
    vehicles, shipments, conflicts = set(changed_inputs["vehicles"]), set(changed_inputs["shipments"]), []
    by_vehicle = {t["vehicle_id"]: t for t in proposed}
    old_vehicles = {t["vehicle_id"] for t in original}

    def include_route(route_id):
        changed_routes.add(route_id)
        affected_scope.update(s["id"] for s in routes.get(route_id, {}).get("segments", []))

    for trip in proposed:
        if trip["vehicle_id"] not in old_vehicles:
            vehicles.add(trip["vehicle_id"])
            shipments.update(trip["shipment_ids"])
            include_route(trip["route_id"])
    for old, new in zip(original, reevaluated, strict=True):
        replacement = by_vehicle.get(old["vehicle_id"], {})
        old_segments, new_segments = old.get("segment_summaries", {}), new.get("segment_summaries", {})
        differences = {sid for sid in old_segments.keys() | new_segments.keys()
                       if old_segments.get(sid) != new_segments.get(sid)}
        changed = differences or any(old.get(key) != new.get(key)
                                     for key in ("arrival_utc", "exposure", "review_required"))
        moved = any(old.get(key) != replacement.get(key) for key in ("route_id", "departure_utc", "shipment_ids"))
        if changed or moved or new["operational_conflicts"]:
            vehicles.add(old["vehicle_id"])
            shipments.update(old["shipment_ids"])
            include_route(old["route_id"])
            if replacement:
                shipments.update(replacement["shipment_ids"])
                include_route(replacement["route_id"])
            # Scope of affected corridor segments, even when traversal stops at Unknown.
            changed_segments.update(differences)
        if new["operational_conflicts"]:
            conflicts.append({"vehicle": old["vehicle_id"], "reasons": new["operational_conflicts"]})
    return {"routes": sorted(changed_routes), "changed_segment_ids": sorted(changed_segments),
            "segments_on_affected_routes": sorted(affected_scope),
            "vehicles": sorted(vehicles), "shipments": sorted(shipments), "conflicts": conflicts}


def explain_route(best, alternatives):
    if not best["eligible"]:
        return "No listed option passes the modeled eligibility checks. Review forecast coverage and restrictions."
    compared = sum(o["eligible"] for o in alternatives)
    return (f"{best['route_id']} leaves at {best['departure_utc']} after {best['waiting_s']/60:.1f} min waiting. "
            f"Modeled delay is {best['weather_delay_s']/60:.1f} min. Ranked against {compared} other eligible options "
            "using deadlines, review, priority-weighted lateness, exposure, elapsed time and distance.")


def explain_delta(before, after):
    return (f"Modeled on-time shipments changed from {before['on_time']} to {after['on_time']} "
            f"out of {after['requested']}, with assigned shipments changing from "
            f"{before['assigned']} to {after['assigned']}.")


def explain_plan(plan, result, options, reference, baseline_plan, vehicles, shipments, start):
    messages = [explain_delta(reference, result)]
    baseline_by_vehicle = {t["vehicle_id"]: t for t in baseline_plan["trips"]}
    for t in plan["trips"]:
        e = t["exposure"]
        count = sum(o["eligible"] for o in options.get(t["vehicle_id"], []))
        messages.append(
            f"{t['vehicle_id']} carries {', '.join(t['shipment_ids'])} "
            f"({t['load_kg']}/{t['capacity_kg']} kg) on {t['route_id']} at {t['departure_utc']}. "
            f"Wait {t['waiting_s']/60:.1f} min. Modeled delay {t['weather_delay_s']/60:.1f} min. "
            f"High exposure {e['high_s']/60:.1f} min, Severe {e['severe_s']/60:.1f} min. "
            f"Eligible trip alternatives considered for vehicle: {max(0, count - 1)}."
        )
        if t["review_required"]:
            messages.append(f"{t['vehicle_id']} requires review for modeled risk or incomplete or stale weather.")
        if t.get("hazards"):
            messages.append(f"{t['vehicle_id']} modeled hazards include {', '.join(t['hazards'])}.")
        if t.get("missing_inputs"):
            messages.append(f"{t['vehicle_id']} has missing inputs for {', '.join(t['missing_inputs'])}.")
        original = baseline_by_vehicle.get(t["vehicle_id"])
        if original and (original["route_id"], original["departure_utc"]) != (t["route_id"], t["departure_utc"]):
            difference = (t["elapsed_s"] - original["elapsed_s"]) / 60
            messages.append(f"{t['vehicle_id']} changes route or departure relative to the conventional plan. "
                            f"Modeled elapsed time changes by {difference:+.1f} min, including waiting.")
    for item in result["missed_targets"]:
        messages.append(f"{item['id']} misses its soft target by {item['lateness_s']/60:.1f} modeled minutes.")
    for sid in result["missed_deadlines"]:
        messages.append(f"Committed shipment {sid} is modeled to miss its mandatory deadline. Review the dispatched trip.")
    for shipment in shipments:
        sid = shipment["id"]
        if sid not in result["unassigned"]:
            continue
        fitting = [v["id"] for v in vehicles if v["capacity_kg"] >= shipment["weight_kg"]]
        if plan["status"] not in ("OPTIMAL", "FEASIBLE"):
            why = "The solver has no feasible assignment result to report."
        elif not fitting:
            why = "No available vehicle has enough capacity for this shipment."
        elif not any(o["eligible"] for vid in fitting for o in options[vid]):
            why = "No vehicle that can carry it has an eligible route and departure."
        elif not any(o["eligible"] and meets_deadline(o, shipment, start) for vid in fitting for o in options[vid]):
            why = "No eligible modeled arrival meets its mandatory deadline."
        else:
            why = "The modeled allocation left it unassigned under capacity, locks and service priorities."
        messages.append(f"{sid} is unassigned. {why}")
    messages.append(f"Solver status {plan['status']} applies to the enumerated options and modeled constraints.")
    return messages
