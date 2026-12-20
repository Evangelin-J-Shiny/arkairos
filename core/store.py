"""Supabase Postgres storage (same interface as JSON store)."""
import os
import time
from datetime import datetime
from pathlib import Path
from dotenv import load_dotenv
from supabase import create_client

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
if SUPABASE_URL.endswith("/rest/v1"):
    SUPABASE_URL = SUPABASE_URL[: -len("/rest/v1")]
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in .env")

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

# Keep these names for compatibility (no-op placeholders)
DATA_DIR = Path("data")
USERS_FILE = DATA_DIR / "users.json"
WORKSPACES_DIR = DATA_DIR / "workspaces"
PRESENCE_TTL = 15

def _ensure():
    pass

def _atomic_write(path, data):
    pass

# ---------- USERS ----------
def _read_users() -> dict:
    res = supabase.table("users").select("*").execute()
    out = {}
    for row in res.data or []:
        out[row["username"]] = {
            "username": row["username"],
            "password_hash": row["password_hash"],
            "recovery_hash": row.get("recovery_hash") or "",
            "created_at": row.get("created_at") or "",
            "workspace_ids": row.get("workspace_ids") or [],
        }
    return out

def get_user(username: str):
    res = supabase.table("users").select("*").eq("username", username).execute()
    if not res.data:
        return None
    row = res.data[0]
    return {
        "username": row["username"],
        "password_hash": row["password_hash"],
        "recovery_hash": row.get("recovery_hash") or "",
        "created_at": row.get("created_at") or "",
        "workspace_ids": row.get("workspace_ids") or [],
    }

def user_exists(username: str) -> bool:
    return get_user(username) is not None

def create_user(username: str, password_hash: str, recovery_hash: str = "") -> dict:
    if user_exists(username):
        raise ValueError("Username already exists")
    supabase.table("users").insert({
        "username": username,
        "password_hash": password_hash,
        "recovery_hash": recovery_hash,
        "workspace_ids": [],
    }).execute()
    return get_user(username)

def add_workspace_to_user(username: str, ws_id: str):
    user = get_user(username)
    if not user:
        return
    ids = user.get("workspace_ids") or []
    if ws_id not in ids:
        ids.append(ws_id)
        supabase.table("users").update({"workspace_ids": ids}).eq("username", username).execute()

def remove_workspace_from_user(username: str, ws_id: str):
    user = get_user(username)
    if not user:
        return
    ids = user.get("workspace_ids") or []
    if ws_id in ids:
        ids.remove(ws_id)
        supabase.table("users").update({"workspace_ids": ids}).eq("username", username).execute()

# ---------- WORKSPACES ----------
def _ws_path(ws_id: str) -> Path:
    return WORKSPACES_DIR / f"{ws_id}.json"

def save_workspace(ws: dict):
    supabase.table("workspaces").upsert({
        "id": ws["id"],
        "owner": ws.get("owner", ""),
        "data": ws,
    }).execute()

def get_workspace(ws_id: str):
    res = supabase.table("workspaces").select("data").eq("id", ws_id).execute()
    if not res.data:
        return None
    return res.data[0]["data"]

def list_user_workspaces(username: str) -> list[dict]:
    user = get_user(username)
    if not user:
        return []
    out = []
    for wid in user.get("workspace_ids", []):
        ws = get_workspace(wid)
        if ws:
            out.append(ws)
    return out

def delete_workspace(ws_id: str, owner: str):
    supabase.table("workspaces").delete().eq("id", ws_id).execute()
    supabase.table("activity").delete().eq("ws_id", ws_id).execute()
    remove_workspace_from_user(owner, ws_id)

# ---------- ACTIVITY ----------
def _activity_path(ws_id: str) -> Path:
    return DATA_DIR / "activity" / f"{ws_id}.json"

def append_activity(ws_id: str, kind: str, message: str, actor: str = "manager", task_id: str | None = None):
    res = supabase.table("activity").select("events").eq("ws_id", ws_id).execute()
    events = res.data[0]["events"] if res.data and res.data[0].get("events") else []
    events.append({
        "id": f"{int(time.time()*1000)}",
        "ts": datetime.utcnow().isoformat(),
        "kind": kind,
        "message": message,
        "actor": actor,
        "task_id": task_id,
    })
    events = events[-200:]
    supabase.table("activity").upsert({"ws_id": ws_id, "events": events}).execute()

def get_activity(ws_id: str) -> list[dict]:
    res = supabase.table("activity").select("events").eq("ws_id", ws_id).execute()
    if not res.data:
        return []
    return res.data[0].get("events") or []

# ---------- PRESENCE ----------
def heartbeat(username: str, workspace_id: str | None = None):
    supabase.table("presence").upsert({
        "username": username,
        "workspace_id": workspace_id,
        "last_seen": time.time(),
    }).execute()

def who_is_online() -> list[dict]:
    res = supabase.table("presence").select("*").execute()
    now = time.time()
    out = []
    for row in res.data or []:
        if now - (row.get("last_seen") or 0) <= PRESENCE_TTL:
            out.append({"username": row["username"], "workspace_id": row.get("workspace_id")})
    return out

def leave_presence(username: str):
    supabase.table("presence").delete().eq("username", username).execute()