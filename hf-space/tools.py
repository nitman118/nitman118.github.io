"""The data science tools the agent can call.

Each tool is an ordinary Python function. The agent never runs its own code:
it can only pick one of these tools and fill in its arguments, which keeps a
public demo safe. Every tool returns:

  result: a small, JSON-friendly summary that is sent back to the language model
  chart:  optional data for the web page to draw (the model never sees it)
"""

from __future__ import annotations

import re
from typing import Any, Callable

import duckdb
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import IsolationForest

import factory_data

DATA = factory_data.build()
FIRST_DAY = DATA["production"]["date"].min()
LAST_DAY = DATA["production"]["date"].max()
METRICS = ["oee", "availability", "performance", "quality", "downtime_min", "scrap_rate"]
SENSORS = ["vibration_mm_s", "temperature_c", "pressure_bar"]


class ToolError(ValueError):
    """A mistake in the arguments. The message goes back to the model so it can retry."""


# ---------- helpers ----------

def _line(value: Any, allow_all: bool = False) -> str | None:
    if value in (None, "", "all", "All") and allow_all:
        return None
    m = re.search(r"([123])", str(value or ""))
    if not m:
        raise ToolError(f"Unknown line {value!r}. Use one of {factory_data.LINES}.")
    return f"Line {m.group(1)}"


def _date(value: Any, default: pd.Timestamp) -> pd.Timestamp:
    if value in (None, ""):
        return default
    try:
        ts = pd.Timestamp(value)
    except (ValueError, TypeError):
        raise ToolError(f"Could not read date {value!r}. Use YYYY-MM-DD.")
    return min(max(ts.normalize(), FIRST_DAY), LAST_DAY)


def _range(start: Any, end: Any) -> tuple[pd.Timestamp, pd.Timestamp]:
    s, e = _date(start, FIRST_DAY), _date(end, LAST_DAY)
    if s > e:
        raise ToolError("start_date is after end_date.")
    return s, e


def _with_kpis(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["availability"] = df.run_min / df.planned_min
    df["performance"] = df.total_count / (df.run_min * df.ideal_rate_per_min)
    df["quality"] = df.good_count / df.total_count
    df["oee"] = df.availability * df.performance * df.quality
    df["scrap_rate"] = 1 - df.quality
    return df


def _production(line: str | None, start: pd.Timestamp, end: pd.Timestamp) -> pd.DataFrame:
    p = DATA["production"]
    p = p[(p.date >= start) & (p.date <= end)]
    if line:
        p = p[p.line == line]
    return _with_kpis(p)


def _aggregate_kpis(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Sum the counts first, then compute the ratios (averaging ratios would be wrong)."""
    g = df.groupby(by, as_index=False)[["planned_min", "run_min", "downtime_min", "total_count", "good_count"]].sum()
    ideal = df.groupby(by)["ideal_rate_per_min"].first().values
    g["availability"] = g.run_min / g.planned_min
    g["performance"] = g.total_count / (g.run_min * ideal)
    g["quality"] = g.good_count / g.total_count
    g["oee"] = g.availability * g.performance * g.quality
    return g


def _pct(x: float) -> float:
    return round(float(x) * 100, 1)


def _verdict(p: float) -> str:
    return "a real change" if p < 0.01 else "possibly real" if p < 0.05 else "not distinguishable from normal variation"


# ---------- tools ----------

def get_dataset_overview() -> dict:
    tables = {
        name: {
            "description": factory_data.TABLE_DOCS[name],
            "rows": len(df),
            "columns": {c: str(t) for c, t in df.dtypes.items()},
        }
        for name, df in DATA.items()
    }
    return {
        "result": {
            "plant": "Packaging plant with three lines, three 8-hour shifts a day.",
            "lines": factory_data.LINES,
            "machines": factory_data.MACHINES,
            "date_range": [str(FIRST_DAY.date()), str(LAST_DAY.date())],
            "today": str(factory_data.TODAY.date()),
            "tables": tables,
        }
    }


def oee_trend(line: str | None = None, start_date: str | None = None, end_date: str | None = None, group_by: str = "week") -> dict:
    line = _line(line, allow_all=True)
    s, e = _range(start_date, end_date)
    df = _production(line, s, e)
    if group_by == "shift":
        g = _aggregate_kpis(df, ["shift"])
        keys = g["shift"].tolist()
    else:
        freq = "W-MON" if group_by == "week" else "D"
        df["period"] = df.date.dt.to_period(freq).dt.start_time if group_by == "week" else df.date
        g = _aggregate_kpis(df, ["period"])
        keys = [str(k.date()) for k in g["period"]]
    rows = [
        {"period": k, "oee_pct": _pct(r.oee), "availability_pct": _pct(r.availability), "performance_pct": _pct(r.performance), "quality_pct": _pct(r.quality)}
        for k, r in zip(keys, g.itertuples())
    ]
    total = _aggregate_kpis(df.assign(_all=1), ["_all"]).iloc[0]
    label = line or "All lines"
    return {
        "result": {
            "line": label,
            "range": [str(s.date()), str(e.date())],
            "overall": {"oee_pct": _pct(total.oee), "availability_pct": _pct(total.availability), "performance_pct": _pct(total.performance), "quality_pct": _pct(total.quality)},
            "by_" + group_by: rows[-20:],
        },
        "chart": {
            "type": "bar" if group_by == "shift" else "line",
            "title": f"OEE by {group_by}, {label}",
            "x": keys,
            "unit": "%",
            "series": [{"name": "OEE", "values": [r["oee_pct"] for r in rows]}],
        },
    }


def compare_periods(line: str, metric: str, a_start: str, a_end: str, b_start: str, b_end: str) -> dict:
    """Is the difference between two periods real, or noise? Welch's t-test on per-shift values."""
    line = _line(line)
    if metric not in METRICS:
        raise ToolError(f"metric must be one of {METRICS}.")
    a = _production(line, *_range(a_start, a_end))[metric]
    b = _production(line, *_range(b_start, b_end))[metric]
    if len(a) < 3 or len(b) < 3:
        raise ToolError("Each period needs at least a few days of data.")
    t, p = stats.ttest_ind(a, b, equal_var=False)
    pooled = np.sqrt((a.var(ddof=1) + b.var(ddof=1)) / 2) or 1e-9
    d = (b.mean() - a.mean()) / pooled
    scale = 1 if metric == "downtime_min" else 100
    unit = "min per shift" if metric == "downtime_min" else "percentage points"
    verdict = _verdict(p)
    return {
        "result": {
            "line": line,
            "metric": metric,
            "unit": unit,
            "period_a": {"range": [a_start, a_end], "mean": round(a.mean() * scale, 2), "shifts": int(len(a))},
            "period_b": {"range": [b_start, b_end], "mean": round(b.mean() * scale, 2), "shifts": int(len(b))},
            "change": round((b.mean() - a.mean()) * scale, 2),
            "welch_t_test_p_value": float(f"{p:.2g}"),
            "effect_size_cohens_d": round(float(d), 2),
            "verdict": verdict,
        },
        "chart": {
            "type": "bar",
            "title": f"{metric.replace('_', ' ')} on {line}: before vs after",
            "x": [f"{a_start} to {a_end}", f"{b_start} to {b_end}"],
            "unit": "" if metric == "downtime_min" else "%",
            "series": [{"name": metric, "values": [round(a.mean() * scale, 1), round(b.mean() * scale, 1)]}],
        },
    }


def compare_oee_parts(line: str, a_start: str, a_end: str, b_start: str, b_end: str) -> dict:
    """Which part of OEE moved? Welch's t-test on OEE, availability, performance and quality at once."""
    line = _line(line)
    a = _production(line, *_range(a_start, a_end))
    b = _production(line, *_range(b_start, b_end))
    if len(a) < 3 or len(b) < 3:
        raise ToolError("Each period needs at least a few days of data.")
    rows = []
    for m in ("oee", "availability", "performance", "quality"):
        _, p = stats.ttest_ind(a[m], b[m], equal_var=False)
        rows.append(
            {
                "metric": m,
                "before_pct": round(a[m].mean() * 100, 1),
                "after_pct": round(b[m].mean() * 100, 1),
                "change_points": round((b[m].mean() - a[m].mean()) * 100, 1),
                "welch_p_value": float(f"{p:.2g}"),
                "verdict": _verdict(p),
            }
        )
    parts = [r for r in rows if r["metric"] != "oee"]
    biggest = min(parts, key=lambda r: r["change_points"])
    return {
        "result": {
            "line": line,
            "period_a": [a_start, a_end],
            "period_b": [b_start, b_end],
            "rows": rows,
            "largest_drop": biggest["metric"],
        },
        "chart": {
            "type": "bar",
            "title": f"Change vs the earlier period, {line} (percentage points)",
            "x": [r["metric"].capitalize() if r["metric"] != "oee" else "OEE" for r in rows],
            "unit": " pts",
            "series": [{"name": "Change", "values": [r["change_points"] for r in rows]}],
        },
    }


def downtime_pareto(line: str | None = None, start_date: str | None = None, end_date: str | None = None, by: str = "reason", reason: str | None = None) -> dict:
    line = _line(line, allow_all=True)
    if by not in ("reason", "machine", "shift", "line"):
        raise ToolError("by must be reason, machine, shift or line.")
    s, e = _range(start_date, end_date)
    ev = DATA["downtime_events"]
    ev = ev[(ev.date >= s) & (ev.date <= e)]
    if line:
        ev = ev[ev.line == line]
    if reason:
        ev = ev[ev.reason.str.lower() == reason.lower()]
        if ev.empty:
            raise ToolError(f"No events with reason {reason!r}. Reasons: {sorted(DATA['downtime_events'].reason.unique())}.")
    g = ev.groupby(by).agg(minutes=("duration_min", "sum"), events=("event_id", "count"), avg_min=("duration_min", "mean"))
    g = g.sort_values("minutes", ascending=False)
    total = g.minutes.sum() or 1
    rows = [
        {by: k, "minutes": round(r.minutes), "events": int(r.events), "avg_min_per_event": round(r.avg_min, 1), "share_pct": round(100 * r.minutes / total, 1)}
        for k, r in g.iterrows()
    ]
    title = f"Downtime by {by}, {line or 'all lines'}" + (f" ({reason})" if reason else "")
    return {
        "result": {"line": line or "All lines", "range": [str(s.date()), str(e.date())], "total_minutes": round(total), "rows": rows[:12]},
        "chart": {"type": "bar", "title": title, "x": [str(r[by]) for r in rows[:8]], "unit": " min", "series": [{"name": "Minutes", "values": [r["minutes"] for r in rows[:8]]}]},
    }


def detect_sensor_anomalies(line: str, sensor: str = "vibration_mm_s", start_date: str | None = None, end_date: str | None = None) -> dict:
    """Two checks: an Isolation Forest for unusual hours, and a linear trend for slow drift."""
    line = _line(line)
    if sensor not in SENSORS:
        raise ToolError(f"sensor must be one of {SENSORS}.")
    s, e = _range(start_date, end_date)
    df = DATA["sensor_readings"]
    df = df[(df.line == line) & (df.ts >= s) & (df.ts < e + pd.Timedelta(days=1))].sort_values("ts").copy()
    v = df[sensor]
    # Features: the value, how it differs from the last 24 h, and how fast it changes.
    df["dev_24h"] = v - v.rolling(24, min_periods=1).mean()
    df["delta_1h"] = v.diff().fillna(0)
    feats = df[[sensor, "dev_24h", "delta_1h"]].to_numpy()
    model = IsolationForest(n_estimators=200, contamination=0.01, random_state=0).fit(feats)
    df["anomaly"] = model.predict(feats) == -1

    # Group anomalous hours that are close together into episodes.
    episodes = []
    for ts, row in df[df.anomaly].iterrows():
        t = row.ts
        if episodes and t - episodes[-1]["end"] <= pd.Timedelta(hours=3):
            episodes[-1]["end"] = t
            episodes[-1]["peak"] = max(episodes[-1]["peak"], row[sensor], key=lambda x: abs(x - v.median()))
            episodes[-1]["hours"] += 1
        else:
            episodes.append({"start": t, "end": t, "peak": row[sensor], "hours": 1})

    daily = df.set_index("ts")[sensor].resample("D").mean()
    x = np.arange(len(daily))
    slope, _, r, p_trend, _ = stats.linregress(x, daily.values)
    weekly = daily.resample("W-MON", label="left", closed="left").mean()
    return {
        "result": {
            "line": line,
            "sensor": sensor,
            "range": [str(s.date()), str(e.date())],
            "normal_level_median": round(float(v.median()), 2),
            "anomaly_episodes": [
                {"start": str(ep["start"]), "end": str(ep["end"]), "hours": ep["hours"], "peak": round(float(ep["peak"]), 2)} for ep in episodes[:10]
            ],
            "trend": {
                "change_per_week": round(float(slope * 7), 3),
                "r_squared": round(float(r**2), 2),
                "p_value": float(f"{p_trend:.2g}"),
                "drifting": bool(p_trend < 0.01 and r**2 > 0.3),
            },
            "weekly_mean": {str(k.date()): round(float(val), 2) for k, val in weekly.items()},
        },
        "chart": {
            "type": "line",
            "title": f"{sensor} on {line}, daily mean",
            "x": [str(d.date()) for d in daily.index],
            "unit": "",
            "series": [{"name": sensor, "values": [round(float(val), 2) for val in daily.values]}],
            "markers": [
                {"x": str(ep["start"].normalize().date()), "label": f"Anomaly {ep['start']:%d %b %H:%M}, peak {ep['peak']:.1f}"}
                for ep in episodes[:10]
            ],
        },
    }


def correlate(line: str, x: str, y: str, start_date: str | None = None, end_date: str | None = None) -> dict:
    """Spearman correlation between two daily series (sensors or production KPIs)."""
    line = _line(line)
    s, e = _range(start_date, end_date)
    allowed = SENSORS + METRICS + ["minor_stops"]
    for m in (x, y):
        if m not in allowed:
            raise ToolError(f"{m!r} is not available. Choose from {allowed}.")
    daily = _aggregate_kpis(_production(line, s, e), ["date"]).set_index("date")
    daily["scrap_rate"] = 1 - daily.quality
    sens = DATA["sensor_readings"]
    sens = sens[(sens.line == line)].set_index("ts")[SENSORS].resample("D").mean()
    ev = DATA["downtime_events"]
    minor = ev[(ev.line == line) & (ev.reason == "Minor stop / jam")].groupby("date").size()
    daily = daily.join(sens, how="left").join(minor.rename("minor_stops"), how="left").fillna({"minor_stops": 0})
    rho, p = stats.spearmanr(daily[x], daily[y])
    strength = "strong" if abs(rho) >= 0.6 else "moderate" if abs(rho) >= 0.3 else "weak"
    sx = 100 if x in METRICS and x != "downtime_min" else 1
    sy = 100 if y in METRICS and y != "downtime_min" else 1
    return {
        "result": {
            "line": line,
            "x": x,
            "y": y,
            "days": int(len(daily)),
            "spearman_rho": round(float(rho), 2),
            "p_value": float(f"{p:.2g}"),
            "reading": f"{strength} {'positive' if rho > 0 else 'negative'} relationship; correlation alone does not prove cause",
        },
        "chart": {
            "type": "scatter",
            "title": f"{y} vs {x} per day, {line}",
            "x_label": x,
            "y_label": y,
            "points": [[round(float(a) * sx, 2), round(float(b) * sy, 2)] for a, b in zip(daily[x], daily[y])],
        },
    }


def search_work_orders(line: str | None = None, machine: str | None = None, keyword: str | None = None, start_date: str | None = None, end_date: str | None = None) -> dict:
    line = _line(line, allow_all=True)
    s, e = _range(start_date, end_date)
    wo = DATA["work_orders"]
    wo = wo[(wo.date >= s) & (wo.date <= e)]
    if line:
        wo = wo[wo.line == line]
    if machine:
        wo = wo[wo.machine.str.lower().str.contains(machine.lower(), regex=False)]
    if keyword:
        words = [w for w in re.split(r"\W+", keyword.lower()) if w]
        wo = wo[wo.note.str.lower().apply(lambda n: any(w in n for w in words))]
    rows = [{**r, "date": str(r["date"].date())} for r in wo.to_dict("records")]
    return {"result": {"matches": len(rows), "work_orders": rows}}


def run_sql(query: str) -> dict:
    """Read-only SQL over the four tables, in a locked-down DuckDB with no file or network access."""
    q = (query or "").strip().rstrip(";")
    if not re.match(r"(?is)^\s*(select|with)\b", q) or ";" in q:
        raise ToolError("Only a single SELECT (or WITH ... SELECT) statement is allowed.")
    con = duckdb.connect(":memory:")
    try:
        for name, df in DATA.items():
            con.register(name, df)
        con.execute("SET enable_external_access = false")
        con.execute("SET lock_configuration = true")
        try:
            out = con.execute(f"SELECT * FROM ({q}) LIMIT 50").df()
        except duckdb.Error as exc:
            raise ToolError(f"SQL error: {exc}")
    finally:
        con.close()
    out = out.map(lambda v: str(v) if isinstance(v, (pd.Timestamp, np.datetime64)) or hasattr(v, "isoformat") else v)
    return {"result": {"rows": out.to_dict("records"), "row_count": len(out), "note": "At most 50 rows are returned."}}


# ---------- registry: what the model is told about each tool ----------

DATE = {"type": "string", "description": "YYYY-MM-DD"}
LINE = {"type": "string", "enum": factory_data.LINES}

TOOLS: dict[str, tuple[Callable[..., dict], str, dict]] = {
    "get_dataset_overview": (get_dataset_overview, "Describe the plant, lines, machines, date range and tables. Call this first.", {}),
    "oee_trend": (
        oee_trend,
        "OEE and its three parts (availability, performance, quality) over time or by shift. Omit line for all lines.",
        {"line": LINE, "start_date": DATE, "end_date": DATE, "group_by": {"type": "string", "enum": ["day", "week", "shift"]}},
    ),
    "compare_periods": (
        compare_periods,
        "Compare a metric between two periods on one line with Welch's t-test, to tell a real change from noise.",
        {"line": LINE, "metric": {"type": "string", "enum": METRICS}, "a_start": DATE, "a_end": DATE, "b_start": DATE, "b_end": DATE},
    ),
    "compare_oee_parts": (
        compare_oee_parts,
        "Which part of OEE changed between two periods? Tests OEE, availability, performance and quality at once (Welch's t-test).",
        {"line": LINE, "a_start": DATE, "a_end": DATE, "b_start": DATE, "b_end": DATE},
    ),
    "downtime_pareto": (
        downtime_pareto,
        "Rank downtime minutes by reason, machine, shift or line. Optionally filter to one reason, e.g. 'Changeover'.",
        {"line": LINE, "start_date": DATE, "end_date": DATE, "by": {"type": "string", "enum": ["reason", "machine", "shift", "line"]}, "reason": {"type": "string"}},
    ),
    "detect_sensor_anomalies": (
        detect_sensor_anomalies,
        "Find unusual hours (Isolation Forest) and slow drift (linear trend) in one sensor on one line.",
        {"line": LINE, "sensor": {"type": "string", "enum": SENSORS}, "start_date": DATE, "end_date": DATE},
    ),
    "correlate": (
        correlate,
        "Spearman correlation between two daily series on one line: sensors, KPIs, or minor_stops.",
        {"line": LINE, "x": {"type": "string", "enum": SENSORS + METRICS + ["minor_stops"]}, "y": {"type": "string", "enum": SENSORS + METRICS + ["minor_stops"]}, "start_date": DATE, "end_date": DATE},
    ),
    "search_work_orders": (
        search_work_orders,
        "Search maintenance work orders and technician notes by line, machine and keywords.",
        {"line": LINE, "machine": {"type": "string"}, "keyword": {"type": "string"}, "start_date": DATE, "end_date": DATE},
    ),
    "run_sql": (
        run_sql,
        "Run one read-only SELECT over tables production, downtime_events, sensor_readings, work_orders (DuckDB). Max 50 rows.",
        {"query": {"type": "string"}},
    ),
}

REQUIRED = {
    "compare_oee_parts": ["line", "a_start", "a_end", "b_start", "b_end"],
    "compare_periods": ["line", "metric", "a_start", "a_end", "b_start", "b_end"],
    "detect_sensor_anomalies": ["line"],
    "correlate": ["line", "x", "y"],
    "run_sql": ["query"],
}


def openai_tool_specs() -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": desc,
                "parameters": {"type": "object", "properties": props, "required": REQUIRED.get(name, [])},
            },
        }
        for name, (_, desc, props) in TOOLS.items()
    ]


def call_tool(name: str, args: dict) -> dict:
    if name not in TOOLS:
        raise ToolError(f"There is no tool called {name!r}.")
    fn, _, props = TOOLS[name]
    clean = {k: v for k, v in (args or {}).items() if k in props}
    try:
        return fn(**clean)
    except TypeError as exc:
        raise ToolError(f"Bad arguments for {name}: {exc}")
