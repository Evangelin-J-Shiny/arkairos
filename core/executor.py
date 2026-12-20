"""Executes assigned tasks using the winning agent's real provider + fallback chain."""
from core import store, coordinator
from core.llm import get_provider

def execute_task(ws_id: str, task_id: str) -> tuple[bool, str, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found.", ""
    task = next((t for t in ws.get("tasks", []) if t["id"] == task_id), None)
    if not task:
        return False, "Task not found.", ""
    if task.get("status") not in ("assigned", "in_progress"):
        return False, "Task must be assigned before execution.", ""
    if not coordinator.dependencies_met(ws, task):
        return False, "Blocked: dependencies are not done yet.", ""

    agent = next((a for a in ws.get("agents", []) if a["id"] == task.get("assigned_to")), None)
    if not agent:
        task["status"] = "blocked" if (task.get("depends_on") and not coordinator.dependencies_met(ws, task)) else "created"
        task["assigned_to"] = None
        task["assigned_name"] = None
        task["bids"] = []
        task["result"] = ""
        store.save_workspace(ws)
        store.append_activity(ws_id, "status", f"Task '{task['title']}' reset (assigned agent removed)", task_id=task_id)
        return False, "Assigned agent no longer exists. Task reset — run bidding again.", ""

    if agent["kind"] == "human":
        for a in ws.get("agents", []):
            if a["id"] == agent["id"]:
                a["status"] = "busy"
                break
        task["status"] = "in_progress"
        store.save_workspace(ws)
        store.append_activity(ws_id, "status", f"Human agent '{agent['name']}' started task '{task['title']}'", task_id=task_id)
        return True, "Human task in progress. Enter deliverable below and submit for review.", ""

    prompt = (
        f"You are executing an assigned task in workspace '{ws.get('name')}'.\n"
        f"Task Title: {task['title']}\n"
        f"Required Capability: {task.get('capability_needed', '')}\n"
        f"Task Description: {task.get('description') or 'Provide the requested deliverable.'}\n"
        f"Success Criteria: {task.get('success_criteria') or 'Deliverable must be specific, concrete, and directly usable.'}\n"
        "Produce the exact deliverable now — concise, specific, ready to use. No preamble."
    )
    meta = {
        "task_id": task["id"],
        "title": task["title"],
        "capability": task.get("capability_needed", ""),
        "description": task.get("description", ""),
        "success_criteria": task.get("success_criteria", ""),
    }

    tried_agents = []
    current_agent = agent
    while current_agent is not None:
        tried_agents.append(current_agent["id"])
        try:
            if current_agent["provider"] == "gemini":
                out = get_provider("gemini").generate(prompt, meta=meta)
            elif current_agent["provider"] == "custom":
                out = get_provider("custom", endpoint=current_agent.get("endpoint", "")).generate(prompt, meta=meta)
            else:
                raise RuntimeError(f"Unsupported provider {current_agent['provider']}")

            task["result"] = out[:4000]
            task["status"] = "pending_review"
            task["approval"] = "pending"
            task["assigned_to"] = current_agent["id"]
            task["assigned_name"] = current_agent["name"]
            task["updated_at"] = coordinator._now()
            store.save_workspace(ws)
            store.append_activity(ws_id, "exec", f"AI agent '{current_agent['name']}' completed '{task['title']}' — awaiting review", task_id=task_id)
            return True, f"Task executed by {current_agent['name']}. Awaiting Master review.", out

        except Exception as e:
            store.append_activity(ws_id, "error", f"Execution failed for '{task['title']}' by {current_agent['name']}: {str(e)[:100]}", task_id=task_id)
            next_bid = _next_untried_bid(ws_id, task_id, tried_agents)
            if next_bid:
                current_agent = next((a for a in ws.get("agents", []) if a["id"] == next_bid["agent_id"]), None)
                if current_agent:
                    task["assigned_to"] = current_agent["id"]
                    task["assigned_name"] = current_agent["name"]
                    task["status"] = "assigned"
                    store.save_workspace(ws)
                    store.append_activity(ws_id, "fallback", f"Fallback: '{task['title']}' reassigned to {current_agent['name']}", task_id=task_id)
                    continue
            break

    task["status"] = "created"
    task["assigned_to"] = None
    task["assigned_name"] = None
    store.save_workspace(ws)
    store.append_activity(ws_id, "escalation", f"All AI attempts failed for '{task['title']}' — escalated back to task pool", task_id=task_id)
    return False, "Execution failed by all eligible agents — task reset for re-bidding / Master escalation.", ""

def _next_untried_bid(ws_id: str, task_id: str, tried_agent_ids: list[str]) -> dict | None:
    ws = store.get_workspace(ws_id)
    if not ws:
        return None
    task = next((t for t in ws.get("tasks", []) if t["id"] == task_id), None)
    if not task:
        return None
    weights = coordinator.get_weights(ws)
    bids = [b for b in task.get("bids", []) if b["agent_id"] not in tried_agent_ids]
    for b in bids:
        b["score"] = coordinator.score_bid(b, weights)
    bids.sort(key=lambda x: x["score"], reverse=True)
    return bids[0] if bids else None