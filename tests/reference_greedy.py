"""The greedy rule as it was written up to 0.6.0: every remaining plate is scored for every
placement. Kept as the reference that the faster per-job scoring in ``scheduler.plan`` must
reproduce exactly (see ``test_greedy_equivalence.py``)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from datetime import datetime

from printfarm_planner.fleet import Fleet
from printfarm_planner.model import Job, Plate
from printfarm_planner.scheduler import Dispatcher, PrinterState, Schedule


def reference_plan(
    fleet: Fleet,
    jobs: Sequence[Job],
    start: datetime,
    strategy: str = "fill",
    *,
    initial: Mapping[str, PrinterState] | None = None,
    pinned: Mapping[str, Sequence[Plate]] | None = None,
) -> Schedule:
    state = Dispatcher(fleet, jobs, start, strategy, None, initial=initial, pinned=pinned)
    printers = state.printers
    capable = state.capable
    cal = state.schedule.calendar
    remaining = state.free_plates()
    order = {id(plate): index for index, plate in enumerate(remaining)}
    change = state.labour.plate_change_min
    swap = state.labour.material_change_min

    while remaining or any(state.pinned):
        # Candidates: printers with pinned plates left, printers that can still take a
        # plate, and used printers that cannot and wait for their final plate to be
        # cleared. The printer whose next operator slot comes first is served.
        best: tuple[float, int] | None = None
        for index in range(len(printers)):
            can_run = bool(state.pinned[index]) or any(
                index in capable[p.job.name] for p in remaining
            )
            if not can_run and not state.awaiting_clear(index):
                continue
            slot = state.slot(index)
            if best is None or (slot, index) < best:
                best = (slot, index)
        if best is None:  # pragma: no cover - every remaining plate has a capable printer
            break
        slot, index = best
        if state.pinned[index]:
            state.place(index, state.pinned[index][0])
            continue
        if not any(index in capable[p.job.name] for p in remaining):
            state.clear(index)
            continue

        def key(plate: Plate, slot: float = slot, index: int = index) -> tuple[float, ...]:
            job = plate.job
            needs = state.needs_change(index, job)
            begin = slot + change + (swap if needs else 0.0)
            end = begin + job.print_time_min * printers[index].time_factor
            waiting = cal.earliest_fit(end, change) - end
            due = job.due_min if job.due_min is not None else math.inf
            tail = (-job.print_time_min, len(capable[job.name]), order[id(plate)])
            if strategy == "edd":
                return (-job.priority, due, float(needs), *tail)
            return (-job.priority, round(waiting, 6), float(needs), due, *tail)

        plate = min((p for p in remaining if index in capable[p.job.name]), key=key)
        state.place(index, plate)
        remaining.remove(plate)
    state.clear_all()
    return state.schedule
