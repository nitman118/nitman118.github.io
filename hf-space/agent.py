"""The agent loop: a language model decides which data science tool to call next.

    question -> model -> "call oee_trend(line='Line 2')" -> run the tool
             -> result back to the model -> next tool ... -> written answer

Each step is yielded as an event, so the web page can show the agent's work
live. Two modes:

  llm      a real model, reached over an OpenAI-compatible chat API
           (Hugging Face Inference Providers by default) with tool calling
  replay   no model: a fixed, scripted investigation that uses the same
           tools, so the demo still works without an API key or credits
"""

from __future__ import annotations

import json
import os
import re
import time
from typing import Iterator

import factory_data
from tools import ToolError, call_tool, openai_tool_specs

MAX_STEPS = 10  # tool calls per question: a hard cap on cost and runaway loops
MAX_TOOL_RESULT_CHARS = 5000

SYSTEM_PROMPT = f"""You are a manufacturing data analyst agent for a packaging plant with three lines.
Today is {factory_data.TODAY.date()}. Data covers {factory_data.START.date()} to {factory_data.TODAY.date()}.

Investigate the user's question with the tools, like a good continuous-improvement engineer:
1. Confirm the problem in the numbers (for OEE, look at the trend first).
2. Break it down: which part of OEE moved (availability, performance or quality)? Which downtime reasons, machines or shifts?
3. Form a hypothesis and test it: compare periods with a statistical test, check sensors for anomalies or drift, check correlations.
4. Look for context in the maintenance work orders.
5. Stop when the evidence is clear. Use at most {MAX_STEPS} tool calls.

Rules:
- Before each tool call, write one short sentence on what you are checking and why.
- Only state numbers that came from tool results. Never invent data.
- Say when evidence is only a correlation.

Finish with a short answer in Markdown with these headings:
**Finding** (one or two sentences), **Evidence** (3 to 5 bullets with numbers),
**Likely root cause**, **Confidence** (high, medium or low, and why), **Recommended actions** (2 or 3 bullets).
"""


def _event(kind: str, **data) -> dict:
    return {"type": kind, **data}


def _run_tool(name: str, args: dict, step: int) -> Iterator[dict]:
    """Run one tool and yield its events. Returns (via StopIteration value) the text for the model."""
    yield _event("tool_call", step=step, tool=name, args=args)
    try:
        out = call_tool(name, args)
    except ToolError as exc:
        yield _event("tool_error", step=step, tool=name, error=str(exc))
        return json.dumps({"error": str(exc)})
    yield _event("tool_result", step=step, tool=name, result=out["result"], chart=out.get("chart"))
    return json.dumps(out["result"], default=str)[:MAX_TOOL_RESULT_CHARS]


# ---------------------------------------------------------------- llm mode

def llm_configured() -> bool:
    return bool(os.getenv("LLM_API_KEY") or os.getenv("HF_TOKEN"))


def llm_model() -> str:
    return os.getenv("LLM_MODEL", "openai/gpt-oss-120b")


def run_llm_agent(question: str, client=None) -> Iterator[dict]:
    if client is None:
        from openai import OpenAI

        client = OpenAI(
            base_url=os.getenv("LLM_BASE_URL", "https://router.huggingface.co/v1"),
            api_key=os.getenv("LLM_API_KEY") or os.getenv("HF_TOKEN"),
            timeout=60,
        )
    model = llm_model()
    yield _event("start", mode="llm", model=model)
    messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": question}]
    specs = openai_tool_specs()
    steps = 0

    while True:
        out_of_steps = steps >= MAX_STEPS
        resp = client.chat.completions.create(
            model=model,
            messages=messages,
            tools=specs,
            tool_choice="none" if out_of_steps else "auto",
            temperature=0.2,
            max_tokens=1200,
        )
        msg = resp.choices[0].message
        text = (msg.content or "").strip()
        calls = [] if out_of_steps else list(msg.tool_calls or [])

        if not calls:
            yield _event("answer", text=text or "The model returned no answer.")
            return
        if text:
            yield _event("thought", text=text)

        messages.append(
            {
                "role": "assistant",
                "content": text,
                "tool_calls": [{"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments or "{}"}} for c in calls],
            }
        )
        for c in calls:
            steps += 1
            try:
                args = json.loads(c.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            content = yield from _run_tool(c.function.name, args if isinstance(args, dict) else {}, steps)
            messages.append({"role": "tool", "tool_call_id": c.id, "content": content})


# ---------------------------------------------------------------- replay mode

def _pick_line(q: str, default: str) -> str:
    m = re.search(r"line\s*([123])", q, re.I)
    return f"Line {m.group(1)}" if m else default


def run_scripted_agent(question: str, delay: float = 0.6) -> Iterator[dict]:
    """A fixed plan per kind of question, using the real tools. No language model involved."""
    q = question.lower()
    yield _event("start", mode="replay", model=None)
    step = 0
    results: dict[str, dict] = {}

    def tool(key: str, thought: str, name: str, **args):
        nonlocal step
        step += 1
        time.sleep(delay)  # paced so the page can show each step arriving
        yield _event("thought", text=thought)
        events = list(_run_tool(name, args, step))
        for e in events:
            if e["type"] == "tool_result":
                results[key] = e["result"]
        yield from events

    if "changeover" in q or "shift" in q:
        yield from tool("by_line", "Changeovers are a downtime reason, so first rank changeover minutes by line.", "downtime_pareto", by="line", reason="Changeover")
        worst = results["by_line"]["rows"][0]["line"]
        yield from tool("by_shift", f"{worst} loses the most. Is it every shift, or one in particular?", "downtime_pareto", line=worst, by="shift", reason="Changeover")
        yield from tool("wo", "Look for notes about crews or changeovers in the maintenance log.", "search_work_orders", line=worst, keyword="changeover crew training")
        rows = results["by_shift"]["rows"]
        top, rest = rows[0], rows[1:]
        others = sum(r["avg_min_per_event"] for r in rest) / max(1, len(rest))
        notes = "; ".join(w["note"].rstrip(".") for w in results["wo"]["work_orders"]) or "none found"
        answer = f"""**Finding**
{worst} loses the most time to changeovers, and it is concentrated on the {top['shift']} shift.

**Evidence**
- {worst} has {results['by_line']['rows'][0]['minutes']} changeover minutes in the period, the most of the three lines.
- {top['shift']} shift changeovers average {top['avg_min_per_event']} min, against {others:.1f} min on the other shifts.
- The {top['shift']} shift accounts for {top['share_pct']}% of {worst}'s changeover time.
- Work orders: {notes}

**Likely root cause**
A crew or method difference on the {top['shift']} shift, not the machines, since the same machines change over faster on other shifts.

**Confidence**
Medium: the gap is large and consistent, but the data does not record who did each changeover.

**Recommended actions**
- Run a SMED review of a {top['shift']} changeover against a fast one on another shift.
- Bring forward the planned changeover training and track the average weekly."""
    elif any(w in q for w in ("unusual", "breakdown", "temperature", "spike", "anomal")):
        line = _pick_line(q, "Line 1")
        yield from tool("pareto", f"Start with the biggest downtime reasons on {line}.", "downtime_pareto", line=line, by="reason")
        yield from tool(
            "longest",
            "Averages can hide a one-off. Query the longest single stops directly with SQL.",
            "run_sql",
            query=f"SELECT start_ts, shift, reason, machine, duration_min FROM downtime_events WHERE line = '{line}' ORDER BY duration_min DESC LIMIT 5",
        )
        yield from tool("temp", "A long stop can be preceded by a sensor warning. Scan motor temperature for anomalies.", "detect_sensor_anomalies", line=line, sensor="temperature_c")
        yield from tool("wo", "Check the work orders for what the technicians found.", "search_work_orders", line=line, keyword="tripped motor fault breakdown overtemperature")
        eps = results["temp"]["anomaly_episodes"]
        longest = max(eps, key=lambda e: e["hours"]) if eps else None
        top = results["pareto"]["rows"][0]
        big = results["longest"]["rows"][0]
        notes = "; ".join(f"{w['date']}: {w['note'].rstrip('.')}" for w in results["wo"]["work_orders"]) or "none found"
        answer = f"""**Finding**
{line}'s most unusual event was a {big['duration_min'] / 60:.0f}-hour {big['reason'].lower()} on {big['machine']} starting {big['start_ts']}. {'The temperature anomaly detector flagged the same period (' + longest['start'] + f", {longest['hours']} h)." if longest else 'The temperature data shows no matching anomaly.'}

**Evidence**
- Longest single stop: {big['reason']} on {big['machine']}, {big['duration_min']} min, starting {big['start_ts']}. The next longest is {results['longest']['rows'][1]['duration_min']} min.
- Overall, the top downtime reason on {line} is {top['reason']} ({top['share_pct']}%), so this stop is an outlier, not the usual pattern.
- The Isolation Forest flagged {len(eps)} unusual temperature episode(s); normal level is {results['temp']['normal_level_median']} C.
- Work orders: {notes}

**Likely root cause**
A one-off overheating trip of the main motor, not a recurring problem: the temperature trend is flat (drifting: {results['temp']['trend']['drifting']}).

**Confidence**
Medium to high: sensor data, downtime record and technician note agree on the timing.

**Recommended actions**
- Add a temperature alert well below the trip point, so the next blockage is caught before a stop.
- Add the cooling fan to the PM checklist."""
    else:
        line = _pick_line(q, "Line 2")
        if not re.search(r"line\s*[123]", q):
            yield from tool(
                "rank",
                "No line named, so first rank all three lines by OEE this month with a SQL query.",
                "run_sql",
                query="SELECT line, ROUND(100 * SUM(good_count) / SUM(planned_min * ideal_rate_per_min), 1) AS oee_november_pct "
                "FROM production WHERE date >= '2026-11-01' GROUP BY line ORDER BY oee_november_pct",
            )
            line = results["rank"]["rows"][0]["line"]
        a, b = ("2026-10-01", "2026-11-11"), ("2026-11-12", "2026-11-30")
        yield from tool("trend", f"Focus on {line}. Confirm the problem: look at its weekly OEE.", "oee_trend", line=line, group_by="week")
        yield from tool("parts", "Is the drop real or noise, and which part of OEE moved? Test all four with a t-test.", "compare_oee_parts", line=line, a_start=a[0], a_end=a[1], b_start=b[0], b_end=b[1])
        rows = {r["metric"]: r for r in results["parts"]["rows"]}
        yield from tool("pareto", "Which downtime reasons and machines grew in the recent period?", "downtime_pareto", line=line, by="machine", start_date=b[0], end_date=b[1])
        machine = results["pareto"]["rows"][0]["machine"]
        yield from tool("vib", f"{machine} stops most. Check its vibration for drift or anomalies, an early sign of wear.", "detect_sensor_anomalies", line=line, sensor="vibration_mm_s")
        yield from tool("corr", "Do days with higher vibration also have more minor stops?", "correlate", line=line, x="vibration_mm_s", y="minor_stops")
        yield from tool("wo", f"Look for context on {machine} in the maintenance log.", "search_work_orders", line=line, machine=machine)
        o, v, c = rows["oee"], results["vib"], results["corr"]
        ranked = sorted(("availability", "performance", "quality"), key=lambda m: rows[m]["change_points"])
        if rows[ranked[1]]["change_points"] - rows[ranked[0]]["change_points"] < 1:
            where = f"The loss is split about equally between {ranked[0]} and {ranked[1]}"
        else:
            where = f"The biggest loss is in {ranked[0]}"
        notes = "; ".join(f"{w['date']} ({w['status']}): {w['note'].rstrip('.')}" for w in results["wo"]["work_orders"]) or "none found"
        weekly = list(v["weekly_mean"].values())
        answer = f"""**Finding**
{line}'s OEE fell from {o['before_pct']}% to {o['after_pct']}% since 12 November, which is {o['verdict']} (p = {o['welch_p_value']}). {where}, and the evidence points at {machine}.

**Evidence**
- OEE change {o['change_points']} points, Welch t-test p = {o['welch_p_value']}.
- Change by part: availability {rows['availability']['change_points']}, performance {rows['performance']['change_points']}, quality {rows['quality']['change_points']} points. All three fell.
- {machine} has the most downtime in the recent period: {results['pareto']['rows'][0]['minutes']} min.
- Vibration drifts {'up' if v['trend']['change_per_week'] > 0 else 'down'} by {v['trend']['change_per_week']} mm/s a week (weekly mean {weekly[0]} to {weekly[-1]}), and correlates with minor stops (Spearman rho {c['spearman_rho']}).
- Work orders: {notes}

**Likely root cause**
Wear on {machine}, which causes jams, slower running and scrap. The vibration rose before the losses did, which fits a bearing failing.

**Confidence**
{'High' if c['spearman_rho'] > 0.5 and v['trend']['drifting'] else 'Medium'}: statistics, sensor trend and technician notes agree, though the vibration link is a correlation.

**Recommended actions**
- Expedite the part and schedule the repair on {machine}; until then, plan for the lower rate.
- Add a vibration alert on this machine so the next wear is caught a week earlier.
- Don't let a postponed PM on a critical machine pass without a risk review."""

    time.sleep(delay)
    yield _event("answer", text=answer)


def run_agent(question: str, use_llm: bool) -> Iterator[dict]:
    if not use_llm:
        yield from run_scripted_agent(question)
        return
    try:
        yield from run_llm_agent(question)
    except Exception as exc:  # the model API failed, ran out of credits, timed out...
        yield _event("error", error=f"{type(exc).__name__}: {str(exc)[:300]}")
        yield _event("notice", text="The language model failed, so here is the scripted replay instead.")
        yield from run_scripted_agent(question)
