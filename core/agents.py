"""Agent & Workspace logic. Pure Python, NO Streamlit imports."""
from core import store
from core.models import Workspace, Agent

VALID_MODES = ("ai", "human", "hybrid")
VALID_PROVIDERS = ("gemini", "custom", "human")

def create_workspace(owner: str, name: str, description: str, mode: str) -> tuple[bool, str, dict | None]:
    name = name.strip()
    if len(name) < 2:
        return False, "Workspace name must be at least 2 characters.", None
    if mode not in VALID_MODES:
        return False, "Invalid mode.", None
    ws = Workspace(name=name, description=description.strip(), mode=mode, owner=owner)
    data = ws.model_dump(mode="json")
    store.save_workspace(data)
    store.add_workspace_to_user(owner, ws.id)
    return True, f"Workspace '{name}' created.", data

def update_mode(ws_id: str, mode: str) -> tuple[bool, str]:
    if mode not in VALID_MODES:
        return False, "Invalid mode."
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    ws["mode"] = mode
    store.save_workspace(ws)
    return True, f"Mode switched to {mode.upper()}."

def add_agent(ws_id: str, name: str, kind: str, provider: str, capabilities: list[str], endpoint: str = "") -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    name = name.strip()
    if len(name) < 2:
        return False, "Agent name must be at least 2 characters."
    if kind == "human":
        provider = "human"
        endpoint = ""
    else:
        if provider not in ("gemini", "custom"):
            return False, "Choose Gemini Cloud or Custom Local URL for AI agents."
        if provider == "custom" and not endpoint.strip().startswith("http"):
            return False, "Valid HTTP/HTTPS URL required for Custom/Local AI."

    existing_names = [a["name"].lower() for a in ws.get("agents", [])]
    if name.lower() in existing_names:
        return False, f"Agent '{name}' already exists in this workspace."

    agent = Agent(
        name=name,
        kind=kind,
        provider=provider,
        endpoint=endpoint.strip(),
        capabilities=[c.strip() for c in capabilities if c.strip()],
    )
    ws.setdefault("agents", []).append(agent.model_dump(mode="json"))
    store.save_workspace(ws)
    store.append_activity(ws_id, "agent", f"Registered agent '{name}' ({provider})")
    return True, f"Agent '{name}' registered."

def update_agent(ws_id: str, agent_id: str, name: str, kind: str, provider: str, capabilities: list[str], endpoint: str = "") -> tuple[bool, str]:
    """Edit an existing agent in-place (preserves agent_id)."""
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    target = next((a for a in ws.get("agents", []) if a["id"] == agent_id), None)
    if not target:
        return False, "Agent not found."

    name = name.strip()
    if len(name) < 2:
        return False, "Agent name must be at least 2 characters."

    for a in ws.get("agents", []):
        if a["id"] != agent_id and a["name"].lower() == name.lower():
            return False, f"Another agent is already named '{name}'."

    if kind == "human":
        provider = "human"
        endpoint = ""
    else:
        if provider not in ("gemini", "custom"):
            return False, "Choose Gemini Cloud or Custom Local URL for AI agents."
        if provider == "custom" and not endpoint.strip().startswith("http"):
            return False, "Valid HTTP/HTTPS URL required for Custom/Local AI."

    target["name"] = name
    target["kind"] = kind
    target["provider"] = provider
    target["endpoint"] = endpoint.strip()
    target["capabilities"] = [c.strip() for c in capabilities if c.strip()]
    store.save_workspace(ws)
    store.append_activity(ws_id, "agent", f"Updated agent '{name}'")
    return True, f"Agent '{name}' updated."

def remove_agent(ws_id: str, agent_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    for t in ws.get("tasks", []):
        if t.get("assigned_to") == agent_id and t.get("status") not in ("done",):
            return False, "Cannot remove: agent has an active assigned task. Complete it or edit instead."
    before = len(ws.get("agents", []))
    ws["agents"] = [a for a in ws.get("agents", []) if a["id"] != agent_id]
    if len(ws["agents"]) == before:
        return False, "Agent not found."
    store.save_workspace(ws)
    store.append_activity(ws_id, "agent", f"Removed agent {agent_id}")
    return True, "Agent removed."
def clear_all_agents(ws_id: str) -> tuple[bool, str]:
    """Remove all agents from workspace. Refuses if any task is assigned/in_progress (unless reset first)."""
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    # If tasks are assigned/in_progress, reset them first so agents can be removed cleanly
    for t in ws.get("tasks", []):
        if t.get("status") in ("assigned", "in_progress"):
            t["assigned_to"] = None
            t["assigned_name"] = None
            t["status"] = "bidding" if t.get("bids") else "created"
    count = len(ws.get("agents", []))
    ws["agents"] = []
    store.save_workspace(ws)
    store.append_activity(ws_id, "agent", f"Cleared all agents ({count})")
    return True, f"Cleared {count} agent(s)."