"""A synthetic factory, generated the same way every time (fixed random seed).

Three packaging lines, 60 days, three 8-hour shifts a day. The data hides
three stories for the agent to find:

1. Line 2: the bearing on filler F2 wears out. Vibration creeps up from
   early November, then minor stops, slower running and scrap follow from
   12 November. A planned maintenance job on that bearing was postponed.
2. Line 3: changeovers on the night shift take far longer than on other
   shifts, all period long (a new crew).
3. Line 1: a single 6-hour electrical breakdown on 20 November, with a
   temperature spike on the main motor just before it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

START = pd.Timestamp("2026-10-01")
DAYS = 61  # 1 Oct to 30 Nov 2026
TODAY = pd.Timestamp("2026-11-30")
LINES = ["Line 1", "Line 2", "Line 3"]
SHIFTS = {"Early": 6, "Late": 14, "Night": 22}  # start hour of each shift
PLANNED_MIN = 480
IDEAL_RATE = {"Line 1": 60, "Line 2": 55, "Line 3": 50}  # parts per minute at full speed
MACHINES = {
    "Line 1": ["Filler F1", "Capper C1", "Labeler L1", "Main motor M1"],
    "Line 2": ["Filler F2", "Capper C2", "Labeler L2", "Main motor M2"],
    "Line 3": ["Filler F3", "Capper C3", "Labeler L3", "Main motor M3"],
}

F2_WEAR_START = pd.Timestamp("2026-11-03")  # vibration starts creeping up
F2_SYMPTOMS = pd.Timestamp("2026-11-12")  # stops, slow running and scrap follow
L1_BREAKDOWN = pd.Timestamp("2026-11-20 09:30")


def _f2_wear(ts: pd.Timestamp) -> float:
    """0 before the bearing starts to wear, rising towards 1 at the end."""
    days = (ts - F2_WEAR_START) / pd.Timedelta(days=1)
    return float(np.clip(days / 27, 0, 1))


def build() -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(42)
    production, events, sensors, orders = [], [], [], []
    event_id = 1

    for d in range(DAYS):
        day = START + pd.Timedelta(days=d)
        for line in LINES:
            for shift, hour in SHIFTS.items():
                shift_start = day + pd.Timedelta(hours=hour)
                wear = _f2_wear(shift_start) if line == "Line 2" else 0.0
                symptoms = line == "Line 2" and shift_start >= F2_SYMPTOMS
                shift_events = []

                # One changeover most shifts. Line 3's night crew is slow.
                if rng.random() < 0.7:
                    mean = 55 if (line == "Line 3" and shift == "Night") else 28
                    shift_events.append(("Changeover", rng.choice(MACHINES[line][:3]), max(10, rng.normal(mean, 7))))
                # Minor stops and jams: a few short ones, many more on a worn filler.
                n_minor = rng.poisson(2 + (9 * wear if symptoms else 0))
                for _ in range(n_minor):
                    machine = "Filler F2" if (symptoms and rng.random() < 0.8) else rng.choice(MACHINES[line][:3])
                    shift_events.append(("Minor stop / jam", machine, rng.uniform(2, 8)))
                if rng.random() < 0.08:
                    shift_events.append(("Material shortage", MACHINES[line][0], rng.uniform(15, 45)))
                if rng.random() < 0.05:
                    shift_events.append(("Mechanical breakdown", rng.choice(MACHINES[line]), rng.uniform(20, 70)))
                if rng.random() < 0.04:
                    shift_events.append(("Waiting for operator", MACHINES[line][0], rng.uniform(10, 30)))
                if line == "Line 1" and shift_start <= L1_BREAKDOWN < shift_start + pd.Timedelta(hours=8):
                    shift_events.append(("Electrical fault", "Main motor M1", 360.0))

                downtime = 0.0
                cursor = shift_start + pd.Timedelta(minutes=rng.uniform(5, 30))
                for reason, machine, minutes in shift_events:
                    minutes = float(min(minutes, PLANNED_MIN - downtime - 5))
                    if minutes <= 0:
                        continue
                    if reason == "Electrical fault":
                        cursor = L1_BREAKDOWN
                    events.append(
                        {
                            "event_id": event_id,
                            "line": line,
                            "date": day.date(),
                            "shift": shift,
                            "start_ts": cursor.round("min"),
                            "duration_min": round(minutes, 1),
                            "reason": reason,
                            "machine": machine,
                        }
                    )
                    event_id += 1
                    downtime += minutes
                    cursor += pd.Timedelta(minutes=minutes + rng.uniform(10, 60))

                run_min = PLANNED_MIN - downtime
                speed = rng.normal(0.93, 0.015) - (0.09 * wear if symptoms else 0)
                total = int(run_min * IDEAL_RATE[line] * np.clip(speed, 0.5, 1.0))
                scrap_rate = abs(rng.normal(0.012, 0.004)) + (0.05 * wear if symptoms else 0)
                good = int(total * (1 - scrap_rate))
                production.append(
                    {
                        "date": day.date(),
                        "shift": shift,
                        "line": line,
                        "planned_min": PLANNED_MIN,
                        "downtime_min": round(downtime, 1),
                        "run_min": round(run_min, 1),
                        "ideal_rate_per_min": IDEAL_RATE[line],
                        "total_count": total,
                        "good_count": good,
                    }
                )

        # Hourly sensor readings from each line's filler / main motor.
        for line in LINES:
            for h in range(24):
                ts = day + pd.Timedelta(hours=h)
                vib = rng.normal(2.1, 0.18)
                if line == "Line 2":
                    vib += 2.6 * _f2_wear(ts) ** 1.4 + rng.normal(0, 0.25 * _f2_wear(ts))
                temp = rng.normal(46, 1.2) + 2 * np.sin(2 * np.pi * h / 24)
                if line == "Line 1":
                    lead = (L1_BREAKDOWN - ts) / pd.Timedelta(hours=1)
                    if 0 < lead <= 5:
                        temp += 18 * (1 - lead / 6)  # motor overheats in the hours before
                    elif -6 < lead <= 0:
                        temp = rng.normal(24, 1)  # motor stopped, cools down
                sensors.append(
                    {
                        "ts": ts,
                        "line": line,
                        "machine": MACHINES[line][0] if line != "Line 1" else "Main motor M1",
                        "vibration_mm_s": round(float(vib), 2),
                        "temperature_c": round(float(temp), 1),
                        "pressure_bar": round(float(rng.normal(6.0, 0.08)), 2),
                    }
                )

    orders = [
        ("2026-10-06", "Line 1", "Capper C1", "PM", "Done", "Quarterly PM capper C1, torque heads checked."),
        ("2026-10-09", "Line 3", "Filler F3", "PM", "Done", "Filler F3 nozzles cleaned and calibrated."),
        ("2026-10-14", "Line 2", "Labeler L2", "Corrective", "Done", "Labeler L2 glue roller replaced after label skew."),
        ("2026-10-20", "Line 3", "Capper C3", "Note", "Open", "Night shift has a new crew since October. Changeover training planned for December."),
        ("2026-10-27", "Line 1", "Filler F1", "PM", "Done", "Filler F1 seals replaced as per PM plan."),
        ("2026-11-03", "Line 2", "Filler F2", "PM", "Postponed", "PM on filler F2 main bearing postponed: replacement bearing not in stock, ETA 3 weeks."),
        ("2026-11-10", "Line 3", "Labeler L3", "Corrective", "Done", "Sensor on labeler L3 realigned."),
        ("2026-11-16", "Line 2", "Filler F2", "Note", "Open", "Operators report more jams on filler F2 star wheel. Cleaned and restarted."),
        ("2026-11-19", "Line 2", "Filler F2", "Note", "Open", "Grinding noise from filler F2 drive side, bearing housing warm to the touch."),
        ("2026-11-20", "Line 1", "Main motor M1", "Corrective", "Done", "Main motor M1 tripped on overtemperature. Cooling fan found blocked, cleaned, motor restarted after 6 h."),
        ("2026-11-24", "Line 2", "Filler F2", "Corrective", "Open", "Filler F2 running at reduced speed to limit jams until bearing arrives."),
    ]
    work_orders = pd.DataFrame(
        [
            {"wo_id": f"WO-{1001 + i}", "date": pd.Timestamp(d).date(), "line": l, "machine": m, "type": t, "status": s, "note": n}
            for i, (d, l, m, t, s, n) in enumerate(orders)
        ]
    )

    prod = pd.DataFrame(production)
    prod["date"] = pd.to_datetime(prod["date"])
    ev = pd.DataFrame(events)
    ev["date"] = pd.to_datetime(ev["date"])
    work_orders["date"] = pd.to_datetime(work_orders["date"])
    return {
        "production": prod,
        "downtime_events": ev,
        "sensor_readings": pd.DataFrame(sensors),
        "work_orders": work_orders,
    }


TABLE_DOCS = {
    "production": "One row per line per shift. OEE = availability x performance x quality, where availability = run_min / planned_min, performance = total_count / (run_min x ideal_rate_per_min), quality = good_count / total_count.",
    "downtime_events": "Every stop, with its reason, machine and duration in minutes.",
    "sensor_readings": "Hourly condition monitoring: vibration (mm/s), temperature (C) and pressure (bar) on each line's critical machine.",
    "work_orders": "Maintenance work orders and shift notes written by technicians, in free text.",
}
