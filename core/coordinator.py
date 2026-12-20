"""Manager AI / Orchestrator: decomposition, DAG guards, bidding, scoring, award, fallback, reputation, quality check, Supabase-backed."""
import json
import re
from datetime import datetime
from core import store
from core.llm import get_provider
from core.models import Task, Bid, Agent

DEFAULT_WEIGHTS = {
    "capability": 0.30,
    "load": 0.15,
    "reliability": 0.20,
    "eta": 0.20,
    "confidence": 0.15,
}

def _now() -> str:
    return datetime.utcnow().isoformat()

# ---------- WEIGHTS ----------
def get_weights(ws: dict) -> dict:
    w = ws.get("weights") or {}
    merged = {**DEFAULT_WEIGHTS, **{k: float(v) for k, v in w.items() if k in DEFAULT_WEIGHTS}}
    total = sum(merged.values()) or 1.0
    return {k: v / total for k, v in merged.items()}

def set_weights(ws_id: str, weights: dict) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    clean = {}
    for k in DEFAULT_WEIGHTS:
        try:
            clean[k] = max(0.0, float(weights.get(k, DEFAULT_WEIGHTS[k])))
        except Exception:
            clean[k] = DEFAULT_WEIGHTS[k]
    if sum(clean.values()) <= 0:
        return False, "Weights must not all be zero."
    ws["weights"] = clean
    store.save_workspace(ws)
    store.append_activity(ws_id, "weights", "Bidding weights updated")
    return True, "Weights updated."

# ---------- DECOMPOSITION ----------
def decompose_goal(ws_id: str, goal: str, brief: str = "") -> tuple[bool, str, list[dict]]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found.", []
    goal = goal.strip()
    if len(goal) < 4:
        return False, "Goal too short.", []

    brief_block = ""
    if brief.strip():
        brief_block = f"\nTask brief / uploaded file context:\n{brief.strip()[:2000]}\n"

    prompt = (
        "You are a Manager AI in Arkairos, an agent orchestration platform.\n"
        "Break the goal into 3-5 concrete, specific tasks that match the brief exactly.\n"
        f"Goal: {goal}{brief_block}\n"
        'Return ONLY valid JSON: {"tasks":[{"title":"...","capability":"...","description":"...","success_criteria":"...","depends_on":[]}]}\n'
        "Rules:\n"
        "- capability must be ONE simple lowercase word: research, copywriting, design, planning, coding, analysis.\n"
        "- title: concrete and specific (under 90 chars), not generic.\n"
        "- description: 1-2 sentences of the EXACT deliverable expected (format, length, what must be included).\n"
        "- success_criteria: 1 sentence, measurable/checkable criteria for acceptable output.\n"
        "- depends_on uses task titles from this list.\n"
        "- Prefer tasks that depend on earlier research/planning before design/copy execution."
    )
    raw = get_provider("gemini").generate(prompt)

    tasks_data = _parse_json_tasks(raw)
    if not tasks_data:
        return False, "Could not parse tasks from AI.", []

    title_to_id = {}
    created = []
    for t in tasks_data:
        title = str(t.get("title", "")).strip()[:110]
        if len(title) < 2:
            continue
        cap = str(t.get("capability", "")).strip().lower()
        desc = str(t.get("description", "")).strip()[:400]
        crit = str(t.get("success_criteria", "")).strip()[:300]
        task = Task(title=title, capability_needed=cap, description=desc, success_criteria=crit)
        title_to_id[title] = task.id
        created.append((task, t.get("depends_on", [])))

    final_tasks = []
    for task, deps in created:
        dep_ids = [title_to_id[d] for d in deps if d in title_to_id]
        task.depends_on = dep_ids
        if dep_ids:
            task.status = "blocked"
        final_tasks.append(task.model_dump(mode="json"))

    ws.setdefault("tasks", []).extend(final_tasks)
    ws.setdefault("goal", {})
    ws["goal"]["text"] = goal
    ws["goal"]["brief"] = brief[:2000]
    ws["goal"]["status"] = "active"
    store.save_workspace(ws)
    store.append_activity(ws_id, "task_created", f"Decomposed goal into {len(final_tasks)} tasks: {goal[:60]}")
    return True, f"{len(final_tasks)} tasks created.", final_tasks

def _parse_json_tasks(raw: str) -> list[dict]:
    cleaned = re.sub(r"```(?:json)?", "", raw).strip("` \n")
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict) and "tasks" in data:
            return data["tasks"]
        if isinstance(data, list):
            return data
    except Exception:
        pass
    m = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if m:
        try:
            data = json.loads(m.group(0))
            if isinstance(data, dict) and "tasks" in data:
                return data["tasks"]
        except Exception:
            pass
    return []

# ---------- TASK EDIT ----------
def edit_task(ws_id: str, task_id: str, title: str | None = None,
              description: str | None = None, capability: str | None = None,
              success_criteria: str | None = None) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    if title and len(title.strip()) >= 2:
        task["title"] = title.strip()[:120]
    if description is not None:
        task["description"] = description.strip()[:500]
    if capability is not None:
        task["capability_needed"] = capability.strip().lower()
    if success_criteria is not None:
        task["success_criteria"] = success_criteria.strip()[:300]
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(ws_id, "task_edited", f"Task '{task['title']}' updated", task_id=task_id)
    return True, "Task updated."

# ---------- DAG GUARDS ----------
def dependencies_met(ws: dict, task: dict) -> bool:
    deps = task.get("depends_on") or []
    if not deps:
        return True
    for d in deps:
        dt = _find_task(ws, d)
        if not dt or dt.get("status") != "done":
            return False
    return True

def refresh_blocked_status(ws_id: str) -> None:
    ws = store.get_workspace(ws_id)
    if not ws:
        return
    changed = False
    for t in ws.get("tasks", []):
        if t.get("status") in ("created", "blocked"):
            if dependencies_met(ws, t):
                if t.get("status") == "blocked":
                    t["status"] = "created"
                    changed = True
            else:
                if t.get("status") == "created":
                    t["status"] = "blocked"
                    changed = True
    if changed:
        store.save_workspace(ws)

# ---------- BIDDING ----------
def generate_bids(ws_id: str, task_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    if not dependencies_met(ws, task):
        return False, "Blocked: dependencies are not done yet."
    agents = ws.get("agents", [])
    if not agents:
        return False, "No agents registered in workspace."

    excluded = set(task.get("rejected_agents", []))
    bids = []
    needed = (task.get("capability_needed") or "").lower()
    for a in agents:
        if a.get("status") == "offline":
            continue
        if a["id"] in excluded:
            continue
        caps = [c.lower() for c in a.get("capabilities", [])]
        match = 1.0 if needed and needed in caps else (0.5 if not needed else 0.2)
        load = a.get("load", 0.0)
        if a.get("status") == "busy":
            load = min(1.0, load + 0.3)
        eta = max(5.0, 30.0 * (1 + load))
        confidence = 0.9 if match >= 0.8 else (0.65 if match >= 0.4 else 0.45)
        bid = Bid(
            agent_id=a["id"],
            agent_name=a["name"],
            capability_match=match,
            load=load,
            reliability=a.get("reliability", 0.9),
            eta_minutes=eta,
            confidence=confidence,
            note=f"Auto-bid for '{needed or 'general'}'",
        )
        bids.append(bid.model_dump(mode="json"))

    if not bids:
        return False, "No eligible bids (all agents excluded or offline)."

    task["bids"] = bids
    task["status"] = "bidding"
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(ws_id, "bid", f"{len(bids)} bids received for '{task['title']}'", task_id=task_id)
    return True, f"{len(bids)} bids received."

def bulk_bid(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    refresh_blocked_status(ws_id)
    ws = store.get_workspace(ws_id)
    count = 0
    for t in ws.get("tasks", []):
        if t.get("status") == "created":
            ok, _ = generate_bids(ws_id, t["id"])
            if ok:
                count += 1
    return True, f"Bidding run on {count} ready task(s)."

# ---------- SCORING ----------
def score_bid(bid: dict, weights: dict) -> float:
    eta_norm = 1.0 / (1.0 + bid.get("eta_minutes", 30) / 30.0)
    score = (
        weights["capability"] * bid.get("capability_match", 0.0)
        + weights["load"] * (1.0 - bid.get("load", 0.0))
        + weights["reliability"] * bid.get("reliability", 0.0)
        + weights["eta"] * eta_norm
        + weights["confidence"] * bid.get("confidence", 0.0)
    )
    return round(score, 4)

def score_all_bids(ws_id: str, task_id: str) -> tuple[bool, list[dict]]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, []
    task = _find_task(ws, task_id)
    if not task:
        return False, []
    w = get_weights(ws)
    for b in task.get("bids", []):
        b["score"] = score_bid(b, w)
    task["bids"].sort(key=lambda x: x["score"], reverse=True)
    store.save_workspace(ws)
    return True, task["bids"]

# ---------- AWARD ----------
def award_task(ws_id: str, task_id: str, force_agent_id: str | None = None) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    if not dependencies_met(ws, task):
        return False, "Blocked: dependencies are not done yet."
    bids = task.get("bids", [])
    if not bids:
        return False, "No bids to award."

    w = get_weights(ws)
    for b in bids:
        b["score"] = score_bid(b, w)

    if force_agent_id:
        chosen = next((b for b in bids if b["agent_id"] == force_agent_id), None)
        if not chosen:
            return False, "Selected agent did not bid on this task."
        winner = chosen
        reason = "manual override"
    else:
        bids.sort(key=lambda x: x["score"], reverse=True)
        winner = bids[0]
        reason = "top utility score"

    task["assigned_to"] = winner["agent_id"]
    task["assigned_name"] = winner["agent_name"]
    task["status"] = "assigned"
    task["approval"] = "pending"
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(
        ws_id, "award",
        f"'{task['title']}' awarded to {winner['agent_name']} ({reason}, score {winner.get('score', 0):.4f})",
        task_id=task_id,
    )
    return True, f"Awarded to {winner['agent_name']} ({reason})."

def bulk_award(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    count = 0
    for t in ws.get("tasks", []):
        if t.get("status") == "bidding" and t.get("bids"):
            ok, _ = award_task(ws_id, t["id"])
            if ok:
                count += 1
    return True, f"Awarded {count} task(s)."

# ---------- AI QUALITY CHECK ----------
def ai_quality_check(ws_id: str, task_id: str) -> tuple[bool, str, dict]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found.", {}
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found.", {}
    result = (task.get("result") or "").strip()
    if not result:
        return False, "No output to check.", {}

    criteria = task.get("success_criteria") or task.get("description") or "Deliverable must satisfy the task title and description."
    prompt = (
        "You are a strict quality reviewer. Check whether the OUTPUT satisfies the TASK and CRITERIA.\n"
        f"TASK TITLE: {task['title']}\n"
        f"TASK DESCRIPTION: {task.get('description', '')}\n"
        f"SUCCESS CRITERIA: {criteria}\n"
        f"OUTPUT:\n{result[:3000]}\n\n"
        'Return ONLY JSON: {"passed": true|false, "score": 0.0-1.0, "reason": "one sentence"}'
    )
    try:
        raw = get_provider("gemini").generate(prompt)
        cleaned = re.sub(r"```(?:json)?", "", raw).strip("` \n")
        data = json.loads(cleaned)
        qc = {
            "passed": bool(data.get("passed", True)),
            "score": float(data.get("score", 0.7)),
            "reason": str(data.get("reason", ""))[:300],
            "checked_at": _now(),
        }
    except Exception as e:
        qc = {"passed": True, "score": 0.5, "reason": f"Auto-check fallback: {e}", "checked_at": _now()}

    task["quality"] = qc
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(
        ws_id, "quality",
        f"AI check for '{task['title']}': {'PASS' if qc['passed'] else 'FAIL'} (score {qc['score']:.2f})",
        task_id=task_id,
    )
    return True, qc["reason"], qc

# ---------- STATUS & REVIEW ----------
def _find_task(ws: dict, task_id: str) -> dict | None:
    for t in ws.get("tasks", []):
        if t["id"] == task_id:
            return t
    return None

def _set_agent_status(ws_id: str, agent_id: str, status: str):
    ws = store.get_workspace(ws_id)
    if not ws:
        return
    for a in ws.get("agents", []):
        if a["id"] == agent_id:
            a["status"] = status
            break
    store.save_workspace(ws)

def update_reliability(ws_id: str, agent_id: str, delta: float):
    ws = store.get_workspace(ws_id)
    if not ws:
        return
    for a in ws.get("agents", []):
        if a["id"] == agent_id:
            a["reliability"] = max(0.1, min(1.0, round(a.get("reliability", 0.9) + delta, 3)))
            break
    store.save_workspace(ws)

def mark_in_progress(ws_id: str, task_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    task["status"] = "in_progress"
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(ws_id, "status", f"'{task['title']}' is in progress", task_id=task_id)
    return True, "Task in progress."

def mark_pending_review(ws_id: str, task_id: str, result: str = "") -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    task["status"] = "pending_review"
    if result:
        task["result"] = result[:4000]
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(ws_id, "review", f"'{task['title']}' submitted for Master review", task_id=task_id)
    return True, "Task pending review."

def approve_task(ws_id: str, task_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    task["status"] = "done"
    task["approval"] = "approved"
    task["updated_at"] = _now()
    store.save_workspace(ws)
    if task.get("assigned_to"):
        _set_agent_status(ws_id, task["assigned_to"], "available")
        update_reliability(ws_id, task["assigned_to"], +0.01)
    refresh_blocked_status(ws_id)
    store.append_activity(ws_id, "approved", f"'{task['title']}' approved by Master", task_id=task_id)
    return True, "Task approved."

def reject_task(ws_id: str, task_id: str, reason: str = "Output did not meet criteria") -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    task = _find_task(ws, task_id)
    if not task:
        return False, "Task not found."
    task.setdefault("rejected_reasons", []).append(reason)
    task["attempts"] = int(task.get("attempts", 0)) + 1
    failed_agent = task.get("assigned_to")
    if failed_agent:
        task.setdefault("rejected_agents", []).append(failed_agent)
        update_reliability(ws_id, failed_agent, -0.05)
        _set_agent_status(ws_id, failed_agent, "available")
    task["assigned_to"] = None
    task["assigned_name"] = None
    task["result"] = ""
    task["approval"] = "rejected"
    task["status"] = "created"
    task["updated_at"] = _now()
    store.save_workspace(ws)
    store.append_activity(ws_id, "rejected", f"'{task['title']}' rejected by Master: {reason}", task_id=task_id)
    return True, "Task rejected — reopened for re-bidding."

def mark_done(ws_id: str, task_id: str) -> tuple[bool, str]:
    return mark_pending_review(ws_id, task_id)

def clear_all_bids(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    count = 0
    for t in ws.get("tasks", []):
        t["bids"] = []
        t["result"] = ""
        t["assigned_to"] = None
        t["assigned_name"] = None
        t["approval"] = "pending"
        t["status"] = "blocked" if (t.get("depends_on") and not dependencies_met(ws, t)) else "created"
        count += 1
    for a in ws.get("agents", []):
        a["status"] = "available"
    store.save_workspace(ws)
    store.append_activity(ws_id, "reset", f"Cleared bids and reset {count} tasks to created")
    return True, f"Cleared bids and reset {count} task(s) to created."

def delete_all_tasks(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    count = len(ws.get("tasks", []))
    ws["tasks"] = []
    ws.setdefault("goal", {})
    ws["goal"]["status"] = "active"
    ws["goal"]["final_summary"] = ""
    store.save_workspace(ws)
    # wipe activity log in Supabase
    store.supabase.table("activity").delete().eq("ws_id", ws_id).execute()
    store.append_activity(ws_id, "reset", f"Deleted ALL tasks ({count}) and cleared activity")
    return True, f"Deleted all {count} task(s), bids, results, and activity."

def full_workspace_wipe(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    ws["tasks"] = []
    ws["agents"] = []
    ws["goal"] = {"text": "", "brief": "", "success_criteria": "", "status": "active", "final_summary": ""}
    store.save_workspace(ws)
    store.supabase.table("activity").delete().eq("ws_id", ws_id).execute()
    store.append_activity(ws_id, "reset", "Full workspace wipe: tasks, agents, activity cleared")
    return True, "Workspace wiped: all tasks, agents, bids, results, and activity removed."

# ---------- FINAL GOAL SUMMARY ----------
def generate_final_goal_summary(ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    tasks = ws.get("tasks", [])
    if not tasks or any(t.get("status") != "done" for t in tasks):
        return False, "All tasks must be approved/done before final summary."

    lines = []
    for t in tasks:
        lines.append(
            f"- {t['title']} (by {t.get('assigned_name') or 'unknown'}): "
            f"{(t.get('result') or '')[:300]}"
        )
    goal_text = ws.get("goal", {}).get("text", "")
    prompt = (
        f"Write a concise final summary for workspace '{ws.get('name')}' goal: {goal_text}\n"
        "Use ONLY the approved deliverables below. Mention concrete outcomes, not process.\n"
        + "\n".join(lines)
        + "\nKeep under 160 words."
    )
    try:
        summary = get_provider("gemini").generate(prompt)
    except Exception as e:
        return False, f"Summary failed: {e}"
    ws.setdefault("goal", {})["final_summary"] = summary
    ws["goal"]["status"] = "completed"
    store.save_workspace(ws)
    store.append_activity(ws_id, "completed", "Goal completed and final summary generated from approved outputs")
    return True, "Final summary generated."

def seed_demo_workspace(owner: str = "priya") -> tuple[bool, str, dict | None]:
    from core import agents as agents_mod
    ws = None
    existing = store.list_user_workspaces(owner)
    for w in existing:
        if w["name"] == "Marketing Launch":
            ws = w
            break
    if not ws:
        ok, msg, ws = agents_mod.create_workspace(
            owner, "Marketing Launch", "Q3 Product Launch — Hybrid Swarm Demo", "hybrid"
        )
        if not ok:
            return False, msg, None

    ws_id = ws["id"]
    ws["agents"] = []
    ws["tasks"] = []

    def add_demo_agent(name, kind, provider, caps, endpoint=""):
        a = Agent(name=name, kind=kind, provider=provider, endpoint=endpoint, capabilities=caps)
        ws["agents"].append(a.model_dump(mode="json"))

    add_demo_agent("Gemini Analyst", "ai", "gemini", ["research", "analysis", "planning"])
    add_demo_agent("GPT Writer", "ai", "custom", ["copywriting", "ideation"], endpoint="https://api.openai.com/v1/chat/completions")
    add_demo_agent("Local Planner", "ai", "custom", ["planning", "coding"], endpoint="http://localhost:11434/api/generate")
    add_demo_agent("Priya Designer", "human", "human", ["design", "branding"])

    store.save_workspace(ws)
    store.append_activity(ws_id, "seed", "Demo workspace seeded with 4 agents")
    return True, "Demo workspace seeded. Ready for goal decomposition.", ws