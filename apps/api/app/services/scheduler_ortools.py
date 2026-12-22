"""OR-Tools CP-SAT weekly & cross-cycle experiment scheduler with deterministic greedy fallback.

Models:
- Precedence constraints (depends_on): dependent step starts after predecessor active duration + wait_min.
- Plant incubation/growth wait windows (wait_min): span real wall-clock minutes (overnight / multi-day)
  without occupying daily bench working hours.
- Daily working windows (default 08:30-18:00) and active bench hours per day.
- Mutual exclusion per instrument (no double booking, respecting existing workspace bookings).
- Parallelizability: parallelizable active steps may overlap wait windows (and other parallelizable active
  steps on different instruments), never two active steps needing the same instrument.
- Reagent inventory validation (missing / low_stock / expired warnings) and prep checklist generation.
- Graceful fallback to deterministic greedy constraint scheduler if ortools is unavailable, times out,
  or fails to produce a solution.
"""

from __future__ import annotations

import logging
import math
import re
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Literal

logger = logging.getLogger("plantlab.scheduler")

SolverName = Literal["ortools_cp_sat", "greedy_fallback"]
SolverStatus = Literal["optimal", "feasible", "infeasible"]


@dataclass
class RequiredReagentInput:
    name: str
    quantity: float | None = None
    unit: str | None = None


@dataclass
class SchedulerStepInput:
    id: str
    title: str
    phase: str = "wetlab"
    duration_min: int = 60
    wait_min: int = 0
    parallelizable: bool = True
    depends_on: list[str] = field(default_factory=list)
    instrument_type: str | None = None
    required_reagents: list[RequiredReagentInput] = field(default_factory=list)


@dataclass
class InstrumentInput:
    id: str
    name: str
    category: str | None = None


@dataclass
class InventoryReagentInput:
    id: str
    name: str
    quantity: float | None = None
    unit: str | None = None
    storage_location: str | None = None
    expiry_date: str | None = None


@dataclass
class ExistingRunInput:
    id: str
    title: str
    instrument_id: str | None
    start_time: datetime
    end_time: datetime
    status: str = "planned"


def parse_hhmm(value: str) -> int:
    match = re.fullmatch(r"(\d{1,2}):(\d{2})", value.strip())
    if not match:
        raise ValueError(f"Invalid HH:MM time format: {value!r}")
    hour = int(match.group(1))
    minute = int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        raise ValueError(f"Out-of-range HH:MM time: {value!r}")
    return hour * 60 + minute


def default_week_start(today: date | None = None) -> date:
    ref = today or datetime.now(timezone.utc).date()
    return ref - timedelta(days=ref.weekday())


def _normalize_text(val: str | None) -> str:
    return re.sub(r"\s+", " ", (val or "").strip().lower())


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _match_instruments(
    instrument_type: str | None,
    instruments: list[InstrumentInput],
) -> list[InstrumentInput]:
    if not instrument_type or not instrument_type.strip():
        return []
    q = _normalize_text(instrument_type)
    exact: list[InstrumentInput] = []
    partial: list[InstrumentInput] = []
    for inst in instruments:
        inst_id = _normalize_text(inst.id)
        inst_name = _normalize_text(inst.name)
        inst_cat = _normalize_text(inst.category)
        if q in (inst_id, inst_name, inst_cat) and q:
            exact.append(inst)
        elif (
            (inst_name and (q in inst_name or inst_name in q))
            or (inst_cat and (q in inst_cat or inst_cat in q))
        ):
            partial.append(inst)
    return exact if exact else partial


def _topological_sort(steps: list[SchedulerStepInput]) -> tuple[list[int] | None, list[str]]:
    """Return topological index order or None if a cycle exists."""
    id_to_idx = {s.id: idx for idx, s in enumerate(steps)}
    indegree = [0] * len(steps)
    adj: dict[int, list[int]] = defaultdict(list)

    for idx, step in enumerate(steps):
        for dep_id in step.depends_on:
            if dep_id not in id_to_idx:
                raise ValueError(f"Step {step.id!r} depends on unknown step {dep_id!r}")
            dep_idx = id_to_idx[dep_id]
            if dep_idx == idx:
                return None, [step.id]
            adj[dep_idx].append(idx)
            indegree[idx] += 1

    queue: deque[int] = deque(i for i in range(len(steps)) if indegree[i] == 0)
    order: list[int] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for nxt in adj[cur]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                queue.append(nxt)

    if len(order) != len(steps):
        cyclic = [steps[i].id for i in range(len(steps)) if indegree[i] > 0]
        return None, cyclic
    return order, []


def _parse_expiry_date(raw: str | None) -> date | None:
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip().replace("/", "-").replace(".", "-")
    parts = cleaned.split("-")
    try:
        if len(parts) == 2:
            year, month = int(parts[0]), int(parts[1])
            return date(year, month, 1)
        if len(parts) >= 3:
            return date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
    return None


def _check_reagents(
    steps: list[SchedulerStepInput],
    inventory: list[InventoryReagentInput],
    week_start: date,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Compare required reagents against inventory and emit warnings + reagent prep checklist."""
    aggregated: dict[str, dict[str, Any]] = {}
    for step in steps:
        for req in step.required_reagents:
            norm = _normalize_text(req.name)
            if not norm:
                continue
            entry = aggregated.setdefault(
                norm,
                {
                    "name": req.name.strip(),
                    "quantity": 0.0,
                    "has_quantity": False,
                    "unit": req.unit,
                    "step_ids": [],
                },
            )
            if req.quantity is not None:
                entry["quantity"] += float(req.quantity)
                entry["has_quantity"] = True
            if not entry["unit"] and req.unit:
                entry["unit"] = req.unit
            if step.id not in entry["step_ids"]:
                entry["step_ids"].append(step.id)

    warnings: list[dict[str, Any]] = []
    prep_items: list[dict[str, Any]] = []

    for norm, req in aggregated.items():
        matched: InventoryReagentInput | None = None
        for inv in inventory:
            inv_norm = _normalize_text(inv.name)
            if inv_norm == norm or (norm and inv_norm and (norm in inv_norm or inv_norm in norm)):
                matched = inv
                break

        req_qty = round(req["quantity"], 4) if req["has_quantity"] else None
        req_unit = req["unit"]

        if matched is None:
            warnings.append(
                {
                    "severity": "missing",
                    "reagent_name": req["name"],
                    "required_quantity": req_qty,
                    "required_unit": req_unit,
                    "available_quantity": None,
                    "available_unit": None,
                    "step_ids": req["step_ids"],
                    "message": f"Reagent '{req['name']}' is not found in workspace inventory.",
                }
            )
            prep_items.append(
                {
                    "category": "reagent",
                    "item": req["name"],
                    "status": "action_required",
                    "location": None,
                    "detail": (
                        f"Order / procure {req_qty} {req_unit or ''}".strip()
                        if req_qty is not None
                        else "Order / verify availability before bench start"
                    ),
                    "step_ids": req["step_ids"],
                }
            )
            continue

        expiry = _parse_expiry_date(matched.expiry_date)
        if expiry is not None and expiry < week_start:
            warnings.append(
                {
                    "severity": "expired",
                    "reagent_name": req["name"],
                    "required_quantity": req_qty,
                    "required_unit": req_unit,
                    "available_quantity": matched.quantity,
                    "available_unit": matched.unit,
                    "step_ids": req["step_ids"],
                    "message": (
                        f"Reagent '{matched.name}' expired on {matched.expiry_date} "
                        f"(before week start {week_start.isoformat()})."
                    ),
                }
            )

        low_stock = False
        if matched.quantity is not None:
            if matched.quantity <= 0:
                low_stock = True
            elif req_qty is not None:
                unit_compatible = (
                    not req_unit
                    or not matched.unit
                    or _normalize_text(req_unit) == _normalize_text(matched.unit)
                )
                if unit_compatible and matched.quantity < req_qty:
                    low_stock = True

        if low_stock:
            warnings.append(
                {
                    "severity": "low_stock",
                    "reagent_name": req["name"],
                    "required_quantity": req_qty,
                    "required_unit": req_unit,
                    "available_quantity": matched.quantity,
                    "available_unit": matched.unit,
                    "step_ids": req["step_ids"],
                    "message": (
                        f"Insufficient stock for '{matched.name}': need {req_qty or '>0'} "
                        f"{req_unit or matched.unit or ''}, available {matched.quantity} {matched.unit or ''}."
                    ).strip(),
                }
            )

        prep_items.append(
            {
                "category": "reagent",
                "item": matched.name,
                "status": "warning" if (low_stock or (expiry is not None and expiry < week_start)) else "ready",
                "location": matched.storage_location,
                "detail": (
                    f"Pull from {matched.storage_location}"
                    if matched.storage_location
                    else "Pull from lab stock"
                ),
                "step_ids": req["step_ids"],
            }
        )

    return warnings, prep_items


def _build_existing_busy_map(
    existing_runs: list[ExistingRunInput],
    week_start_dt: datetime,
    horizon_min: int,
) -> dict[str, list[tuple[int, int]]]:
    busy: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for run in existing_runs:
        if not run.instrument_id or run.status == "cancelled":
            continue
        s_min = int((_ensure_utc(run.start_time) - week_start_dt).total_seconds() // 60)
        e_min = int(math.ceil((_ensure_utc(run.end_time) - week_start_dt).total_seconds() / 60))
        if e_min <= 0 or s_min >= horizon_min:
            continue
        clipped_s = max(0, s_min)
        clipped_e = min(horizon_min, e_min)
        if clipped_e > clipped_s:
            busy[run.instrument_id].append((clipped_s, clipped_e))
    return busy


def _solve_cp_sat(
    steps: list[SchedulerStepInput],
    candidates_per_step: list[list[str]],
    existing_busy: dict[str, list[tuple[int, int]]],
    work_start_min: int,
    work_end_min: int,
    horizon_days: int,
    time_limit_seconds: float,
) -> tuple[SolverStatus, list[tuple[int, int, str | None]] | None, str | None]:
    """Solve scheduling problem using Google OR-Tools CP-SAT."""
    from ortools.sat.python import cp_model  # type: ignore[import-untyped]

    model = cp_model.CpModel()
    workday_minutes = work_end_min - work_start_min
    horizon_min = horizon_days * 1440
    id_to_idx = {s.id: idx for idx, s in enumerate(steps)}

    starts: list[Any] = []
    ends: list[Any] = []
    days: list[Any] = []
    active_intervals: list[Any] = []
    inst_intervals: dict[str, list[Any]] = defaultdict(list)
    assign_vars: dict[tuple[int, str], Any] = {}

    for idx, step in enumerate(steps):
        dur = max(1, int(step.duration_min))
        day_var = model.NewIntVar(0, horizon_days - 1, f"day_{idx}")
        if dur <= workday_minutes:
            off_var = model.NewIntVar(work_start_min, work_end_min - dur, f"off_{idx}")
        else:
            # Oversized step starts at workday start (flagged in conflicts)
            off_var = model.NewIntVar(work_start_min, work_start_min, f"off_{idx}")
        start_var = model.NewIntVar(0, horizon_min + dur, f"start_{idx}")
        end_var = model.NewIntVar(0, horizon_min + dur, f"end_{idx}")
        model.Add(start_var == day_var * 1440 + off_var)
        model.Add(end_var == start_var + dur)
        act_iv = model.NewIntervalVar(start_var, dur, end_var, f"act_{idx}")

        days.append(day_var)
        starts.append(start_var)
        ends.append(end_var)
        active_intervals.append(act_iv)

        cands = candidates_per_step[idx]
        if len(cands) == 1:
            inst_intervals[cands[0]].append(act_iv)
        elif len(cands) > 1:
            choice_lits: list[Any] = []
            for inst_key in cands:
                lit = model.NewBoolVar(f"assign_{idx}_{inst_key}")
                opt_iv = model.NewOptionalIntervalVar(
                    start_var, dur, end_var, lit, f"opt_{idx}_{inst_key}"
                )
                inst_intervals[inst_key].append(opt_iv)
                assign_vars[(idx, inst_key)] = lit
                choice_lits.append(lit)
            model.AddExactlyOne(choice_lits)

    # Precedence constraints (including plant wait/incubation windows)
    for idx, step in enumerate(steps):
        for dep_id in step.depends_on:
            dep_idx = id_to_idx[dep_id]
            dep_wait = max(0, int(steps[dep_idx].wait_min))
            model.Add(starts[idx] >= ends[dep_idx] + dep_wait)

    # Instrument mutual exclusion + existing workspace bookings
    for inst_key, intervals in inst_intervals.items():
        for b_idx, (bs, be) in enumerate(existing_busy.get(inst_key, [])):
            fixed_iv = model.NewFixedSizeIntervalVar(bs, be - bs, f"busy_{inst_key}_{b_idx}")
            intervals.append(fixed_iv)
        if len(intervals) > 1:
            model.AddNoOverlap(intervals)

    # Non-parallelizable active bench exclusivity
    for i in range(len(steps)):
        for j in range(i + 1, len(steps)):
            if (not steps[i].parallelizable) or (not steps[j].parallelizable):
                model.AddNoOverlap([active_intervals[i], active_intervals[j]])

    # Daily active bench hours cap
    for d in range(horizon_days):
        day_terms: list[Any] = []
        for idx, step in enumerate(steps):
            dur = max(1, int(step.duration_min))
            if dur > workday_minutes:
                continue
            on_day = model.NewBoolVar(f"on_day_{idx}_{d}")
            model.Add(days[idx] == d).OnlyEnforceIf(on_day)
            model.Add(days[idx] != d).OnlyEnforceIf(on_day.Not())
            day_terms.append(on_day * dur)
        if day_terms:
            model.Add(sum(day_terms) <= workday_minutes)

    # Objective: minimize makespan (including wait completion) + tie-break by earliest starts
    makespan = model.NewIntVar(0, horizon_min + max(s.duration_min + s.wait_min for s in steps), "makespan")
    for idx, step in enumerate(steps):
        model.Add(makespan >= ends[idx] + max(0, int(step.wait_min)))
    model.Minimize(makespan * 1000 + sum(starts))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.5, float(time_limit_seconds))
    solver.parameters.num_search_workers = 4
    status_code = solver.Solve(model)

    if status_code not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        status_name = solver.StatusName(status_code)
        return "infeasible", None, f"CP-SAT status: {status_name}"

    placements: list[tuple[int, int, str | None]] = []
    for idx, step in enumerate(steps):
        s_val = int(solver.Value(starts[idx]))
        e_val = int(solver.Value(ends[idx]))
        cands = candidates_per_step[idx]
        chosen_inst: str | None = None
        if len(cands) == 1:
            chosen_inst = cands[0]
        elif len(cands) > 1:
            for inst_key in cands:
                if solver.Value(assign_vars[(idx, inst_key)]) == 1:
                    chosen_inst = inst_key
                    break
        placements.append((s_val, e_val, chosen_inst))

    final_status: SolverStatus = "optimal" if status_code == cp_model.OPTIMAL else "feasible"
    return final_status, placements, None


def _intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and a_end > b_start


def _solve_greedy_fallback(
    steps: list[SchedulerStepInput],
    topo_order: list[int],
    candidates_per_step: list[list[str]],
    existing_busy: dict[str, list[tuple[int, int]]],
    work_start_min: int,
    work_end_min: int,
    horizon_days: int,
) -> tuple[SolverStatus, list[tuple[int, int, str | None]]]:
    """Deterministic greedy constraint scheduler matching the same constraints as CP-SAT."""
    workday_minutes = work_end_min - work_start_min
    id_to_idx = {s.id: idx for idx, s in enumerate(steps)}

    inst_busy: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for k, intervals in existing_busy.items():
        inst_busy[k].extend(intervals)

    day_used: dict[int, int] = defaultdict(int)
    placed_active: list[tuple[int, int, bool]] = []  # (start, end, parallelizable)
    placements: dict[int, tuple[int, int, str | None]] = {}

    for idx in topo_order:
        step = steps[idx]
        dur = max(1, int(step.duration_min))
        earliest = work_start_min
        for dep_id in step.depends_on:
            dep_idx = id_to_idx[dep_id]
            dep_start, dep_end, _ = placements[dep_idx]
            earliest = max(earliest, dep_end + max(0, int(steps[dep_idx].wait_min)))

        # Snap earliest to a valid workday slot
        start_day = earliest // 1440
        chosen: tuple[int, int, str | None] | None = None

        for d in range(start_day, horizon_days + 30):
            win_start = d * 1440 + work_start_min
            win_end = d * 1440 + work_end_min
            if dur <= workday_minutes and day_used[d] + dur > workday_minutes:
                continue
            if dur > workday_minutes and day_used[d] > 0:
                continue

            candidate_t = max(earliest, win_start)
            latest_start = (win_end - dur) if dur <= workday_minutes else win_start

            while candidate_t <= latest_start:
                cand_end = candidate_t + dur

                # Check non-parallelizable conflicts
                non_par_clash_end: int | None = None
                for ps, pe, p_par in placed_active:
                    if (not step.parallelizable or not p_par) and _intervals_overlap(
                        candidate_t, cand_end, ps, pe
                    ):
                        non_par_clash_end = max(non_par_clash_end or pe, pe)

                if non_par_clash_end is not None:
                    candidate_t = non_par_clash_end
                    continue

                # Check candidate instruments
                cands = candidates_per_step[idx]
                if not cands:
                    chosen = (candidate_t, cand_end, None)
                    break

                best_inst: str | None = None
                earliest_inst_free: int | None = None
                for inst_key in cands:
                    clashes = [
                        pe
                        for ps, pe in inst_busy[inst_key]
                        if _intervals_overlap(candidate_t, cand_end, ps, pe)
                    ]
                    if not clashes:
                        best_inst = inst_key
                        break
                    next_free = max(clashes)
                    earliest_inst_free = (
                        next_free
                        if earliest_inst_free is None
                        else min(earliest_inst_free, next_free)
                    )

                if best_inst is not None:
                    chosen = (candidate_t, cand_end, best_inst)
                    break

                candidate_t = earliest_inst_free if earliest_inst_free is not None else candidate_t + 15

            if chosen is not None:
                s_val, e_val, chosen_inst = chosen
                placements[idx] = chosen
                if dur <= workday_minutes:
                    day_used[d] += dur
                else:
                    day_used[d] = workday_minutes
                placed_active.append((s_val, e_val, step.parallelizable))
                if chosen_inst is not None:
                    inst_busy[chosen_inst].append((s_val, e_val))
                break

        if chosen is None:
            return "infeasible", []

    ordered = [placements[i] for i in range(len(steps))]
    return "feasible", ordered


def optimize_weekly_schedule(
    steps: list[SchedulerStepInput],
    week_start_date: date | str | None = None,
    workday_start: str = "08:30",
    workday_end: str = "18:00",
    instruments: list[InstrumentInput] | None = None,
    inventory_reagents: list[InventoryReagentInput] | None = None,
    existing_runs: list[ExistingRunInput] | None = None,
    time_limit_seconds: float = 5.0,
    force_fallback: bool = False,
) -> dict[str, Any]:
    """Optimize a multi-step plant protocol across a 7-day week + cross-cycle carryover."""
    if isinstance(week_start_date, str):
        ws_date = date.fromisoformat(week_start_date)
    elif isinstance(week_start_date, date):
        ws_date = week_start_date
    else:
        ws_date = default_week_start()

    work_start_min = parse_hhmm(workday_start)
    work_end_min = parse_hhmm(workday_end)
    if work_end_min <= work_start_min:
        raise ValueError("workday_end must be strictly after workday_start")
    workday_minutes = work_end_min - work_start_min

    inst_list = instruments or []
    inv_list = inventory_reagents or []
    runs_list = existing_runs or []

    reagent_warnings, prep_checklist = _check_reagents(steps, inv_list, ws_date)
    instrument_conflicts: list[dict[str, Any]] = []

    if not steps:
        return {
            "solver": "greedy_fallback" if force_fallback else "ortools_cp_sat",
            "status": "optimal",
            "fallback_reason": "forced_fallback" if force_fallback else None,
            "week_start": ws_date.isoformat(),
            "workday_start": workday_start,
            "workday_end": workday_end,
            "scheduled_items": [],
            "next_week_carryover": [],
            "prep_checklist": prep_checklist,
            "reagent_warnings": reagent_warnings,
            "instrument_conflicts": instrument_conflicts,
        }

    # Check duplicate step IDs
    seen_ids: set[str] = set()
    for s in steps:
        if s.id in seen_ids:
            raise ValueError(f"Duplicate step id: {s.id!r}")
        seen_ids.add(s.id)

    # Validate DAG / detect cycles
    topo_order, cyclic_ids = _topological_sort(steps)
    if topo_order is None:
        instrument_conflicts.append(
            {
                "step_id": cyclic_ids[0] if cyclic_ids else None,
                "step_title": None,
                "instrument_type": None,
                "severity": "dependency_cycle",
                "message": f"Dependency cycle detected involving step(s): {', '.join(cyclic_ids)}",
            }
        )
        return {
            "solver": "greedy_fallback" if force_fallback else "ortools_cp_sat",
            "status": "infeasible",
            "fallback_reason": "dependency_cycle",
            "week_start": ws_date.isoformat(),
            "workday_start": workday_start,
            "workday_end": workday_end,
            "scheduled_items": [],
            "next_week_carryover": [],
            "prep_checklist": prep_checklist,
            "reagent_warnings": reagent_warnings,
            "instrument_conflicts": instrument_conflicts,
        }

    # Match instruments and flag missing or oversized-duration warnings
    inst_by_id = {inst.id: inst for inst in inst_list}
    candidates_per_step: list[list[str]] = []

    for step in steps:
        if step.duration_min > workday_minutes:
            instrument_conflicts.append(
                {
                    "step_id": step.id,
                    "step_title": step.title,
                    "instrument_type": step.instrument_type,
                    "severity": "exceeds_workday",
                    "message": (
                        f"Step '{step.title}' active duration ({step.duration_min} min) exceeds "
                        f"configured daily window ({workday_minutes} min)."
                    ),
                }
            )
        if step.instrument_type and step.instrument_type.strip():
            matched = _match_instruments(step.instrument_type, inst_list)
            if matched:
                candidates_per_step.append([m.id for m in matched])
            else:
                virtual_key = f"__virtual__:{_normalize_text(step.instrument_type)}"
                candidates_per_step.append([virtual_key])
                instrument_conflicts.append(
                    {
                        "step_id": step.id,
                        "step_title": step.title,
                        "instrument_type": step.instrument_type,
                        "severity": "missing_instrument",
                        "message": (
                            f"No registered instrument matches '{step.instrument_type}'; "
                            "scheduled with virtual exclusive lock."
                        ),
                    }
                )
        else:
            candidates_per_step.append([])

    # Compute dynamic planning horizon
    total_active_days = math.ceil(sum(max(1, s.duration_min) for s in steps) / max(workday_minutes, 1))
    total_wait_days = math.ceil(sum(max(0, s.wait_min) for s in steps) / 1440)
    horizon_days = min(120, max(21, total_active_days + total_wait_days + 14))
    horizon_min = horizon_days * 1440

    week_start_dt = datetime.combine(ws_date, time(0, 0), tzinfo=timezone.utc)
    existing_busy = _build_existing_busy_map(runs_list, week_start_dt, horizon_min)

    solver_used: SolverName = "ortools_cp_sat"
    solver_status: SolverStatus = "infeasible"
    fallback_reason: str | None = None
    placements: list[tuple[int, int, str | None]] | None = None

    if force_fallback:
        solver_used = "greedy_fallback"
        fallback_reason = "forced_fallback"
    else:
        try:
            solver_status, placements, fail_reason = _solve_cp_sat(
                steps=steps,
                candidates_per_step=candidates_per_step,
                existing_busy=existing_busy,
                work_start_min=work_start_min,
                work_end_min=work_end_min,
                horizon_days=horizon_days,
                time_limit_seconds=time_limit_seconds,
            )
            if placements is None:
                solver_used = "greedy_fallback"
                fallback_reason = fail_reason or "cp_sat_no_solution"
        except ImportError:
            logger.warning("ortools not installed; falling back to deterministic greedy scheduler.")
            solver_used = "greedy_fallback"
            fallback_reason = "ortools_unavailable"
        except Exception as exc:
            logger.warning("CP-SAT failed (%s); falling back to deterministic greedy scheduler.", exc)
            solver_used = "greedy_fallback"
            fallback_reason = f"cp_sat_error: {exc}"

    if solver_used == "greedy_fallback":
        solver_status, greedy_placements = _solve_greedy_fallback(
            steps=steps,
            topo_order=topo_order,
            candidates_per_step=candidates_per_step,
            existing_busy=existing_busy,
            work_start_min=work_start_min,
            work_end_min=work_end_min,
            horizon_days=horizon_days,
        )
        placements = greedy_placements if solver_status != "infeasible" else []

    if not placements:
        return {
            "solver": solver_used,
            "status": "infeasible",
            "fallback_reason": fallback_reason,
            "week_start": ws_date.isoformat(),
            "workday_start": workday_start,
            "workday_end": workday_end,
            "scheduled_items": [],
            "next_week_carryover": [],
            "prep_checklist": prep_checklist,
            "reagent_warnings": reagent_warnings,
            "instrument_conflicts": instrument_conflicts,
        }

    # Precompute wait windows for overlap annotations
    wait_windows: list[tuple[str, int, int]] = []
    for idx, step in enumerate(steps):
        if step.wait_min > 0:
            _, e_val, _ = placements[idx]
            wait_windows.append((step.id, e_val, e_val + step.wait_min))

    week_cutoff_min = 7 * 1440
    scheduled_items: list[dict[str, Any]] = []
    next_week_carryover: list[dict[str, Any]] = []
    instruments_booked: dict[str, set[str]] = defaultdict(set)

    for idx, step in enumerate(steps):
        s_val, e_val, chosen_inst = placements[idx]
        wait_end_val = e_val + max(0, int(step.wait_min))
        day_index = s_val // 1440
        start_dt = week_start_dt + timedelta(minutes=s_val)
        end_dt = week_start_dt + timedelta(minutes=e_val)
        wait_end_dt = week_start_dt + timedelta(minutes=wait_end_val)

        real_inst_id: str | None = None
        inst_name: str | None = None
        if chosen_inst and not chosen_inst.startswith("__virtual__:"):
            real_inst_id = chosen_inst
            inst_obj = inst_by_id.get(chosen_inst)
            inst_name = inst_obj.name if inst_obj else chosen_inst
            instruments_booked[inst_name].add(step.id)
        elif step.instrument_type:
            inst_name = f"{step.instrument_type} (unregistered)"

        overlaps_wait_of = [
            w_step_id
            for w_step_id, w_start, w_end in wait_windows
            if w_step_id != step.id and _intervals_overlap(s_val, e_val, w_start, w_end)
        ]

        item = {
            "step_id": step.id,
            "title": step.title,
            "phase": step.phase,
            "day_index": day_index,
            "start_time": start_dt.isoformat(),
            "end_time": end_dt.isoformat(),
            "wait_end_time": wait_end_dt.isoformat(),
            "duration_min": step.duration_min,
            "wait_min": step.wait_min,
            "parallelizable": step.parallelizable,
            "depends_on": list(step.depends_on),
            "instrument_type": step.instrument_type,
            "instrument_id": real_inst_id,
            "instrument_name": inst_name,
            "overlaps_wait_of": overlaps_wait_of,
            "carryover": s_val >= week_cutoff_min,
        }
        if s_val < week_cutoff_min:
            scheduled_items.append(item)
        else:
            next_week_carryover.append(item)

    scheduled_items.sort(key=lambda x: (x["start_time"], x["step_id"]))
    next_week_carryover.sort(key=lambda x: (x["start_time"], x["step_id"]))

    # Append instrument pre-booking items to prep checklist
    for inst_name, step_ids in sorted(instruments_booked.items()):
        prep_checklist.append(
            {
                "category": "instrument",
                "item": inst_name,
                "status": "ready",
                "location": None,
                "detail": f"Confirm reservation for {len(step_ids)} scheduled step(s)",
                "step_ids": sorted(step_ids),
            }
        )

    return {
        "solver": solver_used,
        "status": solver_status,
        "fallback_reason": fallback_reason,
        "week_start": ws_date.isoformat(),
        "workday_start": workday_start,
        "workday_end": workday_end,
        "scheduled_items": scheduled_items,
        "next_week_carryover": next_week_carryover,
        "prep_checklist": prep_checklist,
        "reagent_warnings": reagent_warnings,
        "instrument_conflicts": instrument_conflicts,
    }
