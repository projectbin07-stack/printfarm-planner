"""The greedy plan scores each job once per placement instead of each plate. It must give
exactly the schedule the plate-by-plate rule gave."""

from __future__ import annotations

import random
import time

import pytest

from helpers import MONDAY_8, fleet, job, printer, random_instance
from printfarm_planner.model import Job
from printfarm_planner.scheduler import PrinterState, Schedule, plan
from reference_greedy import reference_plan


def everything(schedule: Schedule) -> tuple[object, ...]:
    return (
        [
            (
                a.printer,
                a.plate.job.name,
                a.plate.copy,
                a.operator,
                a.ready,
                a.setup_start,
                a.start,
                a.end,
                a.material_change,
                a.loaded,
            )
            for a in schedule.assignments
        ],
        [(u.job.name, sorted(u.reasons)) for u in schedule.unscheduled],
        [repr(c) for c in schedule.clearings],
    )


@pytest.mark.parametrize("strategy", ["fill", "edd"])
@pytest.mark.parametrize("seed", range(40))
def test_same_schedule_as_scoring_every_plate(seed: int, strategy: str) -> None:
    f, jobs = random_instance(seed, plates=6 + seed % 19)
    assert everything(plan(f, jobs, MONDAY_8, strategy)) == everything(
        reference_plan(f, jobs, MONDAY_8, strategy)
    )


def many_copies(seed: int, n_jobs: int = 14) -> list[Job]:
    rng = random.Random(seed)
    return [
        job(
            f"j{i}",
            rng.choice([30, 30, 45, 90, 240]),  # equal times make ties, which the order breaks
            spools=rng.choice([("PLA:black",), ("PLA:white",), ("PETG",), ("ASA",)]),
            copies=rng.randint(1, 9),
            due=rng.choice([None, None, 400, 2000]),
            priority=rng.choice([0, 0, 0, 2]),
        )
        for i in range(n_jobs)
    ]


@pytest.mark.parametrize("strategy", ["fill", "edd"])
@pytest.mark.parametrize("seed", range(25))
def test_same_schedule_on_a_live_fleet_with_many_copies_and_pinned_plates(
    seed: int, strategy: str
) -> None:
    rng = random.Random(1000 + seed)
    f = fleet(
        printer("P1", ams=4, loaded=("PLA:black",)),
        printer("P2", ams=4, loaded=("PETG",)),
        printer("A1", model="A1"),
        printer("M", model="A1 Mini", time_factor=1.1),
        operators=rng.choice([1, 2]),
    )
    jobs = many_copies(seed)
    initial = {
        "P1": PrinterState(available_at_min=rng.choice([0.0, 35.0, 400.0]), plate_on_bed=True),
        "A1": PrinterState(plate_on_bed=rng.random() < 0.5),
        "M": PrinterState(offline=rng.random() < 0.3),
    }
    # Pin a middle copy of a job to a printer that can run it, so its job's queue has a gap.
    probe = plan(f, jobs, MONDAY_8, strategy, initial=initial)
    pinned = {}
    for a in probe.assignments:
        if a.plate.job.copies >= 3 and a.plate.copy == 2:
            pinned = {a.printer: [a.plate]}
            break
    got = plan(f, jobs, MONDAY_8, strategy, initial=initial, pinned=pinned)
    want = reference_plan(f, jobs, MONDAY_8, strategy, initial=initial, pinned=pinned)
    assert everything(got) == everything(want)
    assert len(got.assignments) + sum(u.job.copies for u in got.unscheduled) >= 1


def test_scoring_per_job_is_faster_when_jobs_have_many_copies() -> None:
    f = fleet(*(printer(f"P{i}", ams=4) for i in range(8)), operators=2)
    jobs = [job(f"j{i}", 60 + 7 * i, copies=25, spools=("PLA",)) for i in range(16)]

    def timed(fn: object) -> float:
        started = time.perf_counter()
        fn(f, jobs, MONDAY_8)  # type: ignore[operator]
        return time.perf_counter() - started

    fast = min(timed(plan) for _ in range(2))
    slow = timed(reference_plan)
    assert everything(plan(f, jobs, MONDAY_8)) == everything(reference_plan(f, jobs, MONDAY_8))
    # 400 plates in 16 jobs: several times fewer scorings. A loose bound, so a busy runner
    # does not fail it.
    assert fast < slow / 2, (fast, slow)
