"""All-rounder Manager AI chatbot + Prompt Mode coach. Pure logic, no Streamlit."""
import re
from core import store, coordinator
from core.llm import get_provider

def build_board_summary(ws: dict) -> str:
    tasks = ws.get("tasks", [])
    agents = ws.get("agents", [])
    lines = [
        f"Workspace: {ws.get('name')} (mode {ws.get('mode')})",
        f"Agents ({len(agents)}): " + ", ".join(f"{a['name']} ({a['kind']})" for a in agents),
        f"Tasks ({len(tasks)}):",
    ]
    for t in tasks:
        status = t.get("status", "created")
        who = t.get("assigned_name") or "unassigned"
        res = " · output ready" if t.get("result") else ""
        lines.append(f"- {t['title']} — {status}, {who}{res}")
    return "\n".join(lines)

def explain_award(ws: dict, task_id: str) -> str:
    task = next((t for t in ws.get("tasks", []) if t["id"] == task_id), None)
    if not task:
        return "Task not found."
    bids = task.get("bids", [])
    if not bids:
        return "No bids were placed for that task yet."
    ranked = sorted(bids, key=lambda b: b.get("score", 0), reverse=True)
    winner = ranked[0]
    runner = ranked[1] if len(ranked) > 1 else None
    msg = [
        f"Task '{task['title']}' ({task_id}) awarded to {winner['agent_name']} "
        f"(score {winner.get('score', 0):.4f})."
    ]
    msg.append(
        f"Breakdown: capability={winner.get('capability_match')}, load={winner.get('load')}, "
        f"reliability={winner.get('reliability')}, eta={winner.get('eta_minutes')}m, "
        f"confidence={winner.get('confidence')}."
    )
    if runner:
        msg.append(f"Runner-up: {runner['agent_name']} ({runner.get('score', 0):.4f}).")
    return " ".join(msg)

def _find_task_by_hint(ws: dict, text: str) -> dict | None:
    text_l = text.lower()
    for t in ws.get("tasks", []):
        if t["id"].lower() in text_l or t["title"].lower() in text_l:
            return t
    return None

def _quick_commands(ws_id: str, ws: dict, q: str) -> str | None:
    ql = q.lower().strip()

    if any(k in ql for k in ["show output", "show result", "what did", "output of", "result of", "exact output"]):
        task = _find_task_by_hint(ws, ql)
        if not task:
            done = [t for t in ws.get("tasks", []) if t.get("result")]
            if done:
                task = done[-1]
        if not task:
            return "No completed task output found yet."
        if not task.get("result"):
            return f"Task '{task['title']}' has no output yet (status: {task.get('status')})."
        return (
            f"**Exact output of '{task['title']}' "
            f"(by {task.get('assigned_name') or 'unknown'}):**\n\n{task['result']}"
        )

    if ql.startswith("edit "):
        task = _find_task_by_hint(ws, ql)
        if not task:
            return "Task not found. Mention task id or title."
        new_title = None
        new_cap = None
        parts = q.split()
        for p in parts:
            if p.lower().startswith("title="):
                new_title = p.split("=", 1)[1].strip("'\"")
            if p.lower().startswith("cap=") or p.lower().startswith("capability="):
                new_cap = p.split("=", 1)[1].strip("'\"")
        ok, msg = coordinator.edit_task(ws_id, task["id"], title=new_title, capability=new_cap)
        return f"{msg} ({task['id']})" if ok else msg

    if "bid all" in ql or "run bidding all" in ql or "bulk bid" in ql:
        ok, msg = coordinator.bulk_bid(ws_id)
        return msg
    if "award all" in ql or "bulk award" in ql:
        ok, msg = coordinator.bulk_award(ws_id)
        return msg

    if any(k in ql for k in ["summary", "status", "board", "overview"]):
        return build_board_summary(ws)

    if "online" in ql:
        users = store.who_is_online()
        return "Online now: " + (", ".join(u["username"] for u in users) or "no one")

    if "list agents" in ql:
        agents = ws.get("agents", [])
        if not agents:
            return "No agents registered."
        return "\n".join(
            f"- {a['name']} ({a['kind']}, {a['provider']}) caps: {', '.join(a.get('capabilities', []))}"
            for a in agents
        )

    if "list tasks" in ql:
        tasks = ws.get("tasks", [])
        if not tasks:
            return "No tasks yet."
        return "\n".join(
            f"- [{t['id']}] {t['title']} [{t.get('status')}] assigned={t.get('assigned_name') or '-'}"
            for t in tasks
        )

    if "why" in ql and ("won" in ql or "award" in ql or "winner" in ql):
        task = _find_task_by_hint(ws, ql)
        if not task:
            awarded = [t for t in ws.get("tasks", []) if t.get("assigned_name")]
            task = awarded[-1] if awarded else None
        if task:
            return explain_award(ws, task["id"])
        return "No task has been awarded yet."

    return None

def answer(ws_id: str, question: str) -> str:
    ws = store.get_workspace(ws_id)
    if not ws:
        return "Workspace not found."
    q = question.strip()
    if not q:
        return "Ask me about outputs, agents, tasks, edits, or for a summary."

    quick = _quick_commands(ws_id, ws, q)
    if quick:
        return quick

    summary = build_board_summary(ws)
    prompt = (
        "You are Arkairos Manager AI — precise, concise, and helpful.\n"
        "You have live access to this workspace state:\n"
        f"{summary}\n\n"
        "Answer the user's question directly and specifically. If the question asks about a task, "
        "mention its exact title and status. Keep under 140 words unless asked for detail.\n"
        f"User question: {q}"
    )
    try:
        return get_provider("gemini").generate(prompt)
    except Exception as e:
        return f"(Manager AI offline: {e}). Workspace summary:\n{summary}"

def prompt_coach_answer(ws_id: str, user_story: str, attachment_name: str = "", attachment_text: str = "") -> str:
    """Prompt Mode chatbot: turns story/brief into (a) exact Manager Chat prompt and (b) engineered external-LLM prompt."""
    ws = store.get_workspace(ws_id)
    ws_name = ws.get("name") if ws else "current workspace"
    summary = build_board_summary(ws) if ws else ""

    att_block = ""
    if attachment_text:
        att_block = f"\nAttached file ({attachment_name}):\n{attachment_text[:1500]}\n"

    fence = "```"
    prompt = (
        "You are Arkairos Prompt Coach — a separate AI assistant that turns a user's story, brief, or idea "
        "into TWO exact, ready-to-use prompts:\n"
        "(A) a Manager Chat prompt for Arkairos's in-app Manager AI, and\n"
        "(B) a high-precision engineered prompt for any external LLM (Gemini, ChatGPT, Claude, local LLMs).\n\n"
        f"Workspace state snapshot:\n{summary}\n"
        f"{att_block}"
        f"User's story / conversation:\n{user_story}\n\n"
        "Respond using EXACTLY this structure (keep total under 260 words):\n\n"
        "**Coach take:**\n"
        "<2-3 sentences explaining what the user actually wants to achieve>\n\n"
        "**🎯 Manager Chat Prompt (for Arkairos):**\n"
        f"{fence}text\n"
        "<exact direct command or question to the Arkairos Manager AI, using real task titles/IDs if present>\n"
        f"{fence}\n\n"
        "**🌐 External LLM Prompt (for Gemini / ChatGPT / Claude / local models):**\n"
        f"{fence}text\n"
        "<precision-engineered prompt with role, context, exact task, constraints, and desired output format>\n"
        f"{fence}\n\n"
        "**Why these work:**\n"
        "- <bullet 1>\n"
        "- <bullet 2>"
    )
    try:
        return get_provider("gemini").generate(prompt)
    except Exception as e:
        return (
            f"(Prompt Coach offline: {e})\n\n"
            "**Coach take:**\nCould not reach LLM.\n\n"
            "**🎯 Manager Chat Prompt (for Arkairos):**\n"
            f"{fence}text\n{user_story.strip()}\n{fence}\n\n"
            "**🌐 External LLM Prompt:**\n"
            f"{fence}text\nAct as an expert assistant. Goal: {user_story.strip()}\n"
            "Constraints: Be specific, actionable, and concise. Output format: structured bullet points.\n"
            f"{fence}"
        )