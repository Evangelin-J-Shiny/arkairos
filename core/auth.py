"""bcrypt auth + account settings + workspace/data deletion. Supabase-backed."""
import bcrypt
from core import store

def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False

def register(username: str, password: str, recovery_word: str = "arkairos") -> tuple[bool, str]:
    username = username.strip()
    if len(username) < 3:
        return False, "Username must be at least 3 characters."
    if len(password) < 6:
        return False, "Password must be at least 6 characters."
    if store.user_exists(username):
        return False, "Username already taken."
    rec = (recovery_word or "arkairos").strip().lower()
    store.create_user(username, hash_password(password), recovery_hash=hash_password(rec))
    return True, "Account created. Please log in."

def login(username: str, password: str) -> tuple[bool, str]:
    user = store.get_user(username.strip())
    if not user:
        return False, "No such user."
    if not verify_password(password, user["password_hash"]):
        return False, "Wrong password."
    return True, "Logged in."

def change_password(username: str, old_pw: str, new_pw: str) -> tuple[bool, str]:
    user = store.get_user(username)
    if not user:
        return False, "User not found."
    if not verify_password(old_pw, user["password_hash"]):
        return False, "Current password is incorrect."
    if len(new_pw) < 6:
        return False, "New password must be at least 6 characters."
    store.supabase.table("users").update(
        {"password_hash": hash_password(new_pw)}
    ).eq("username", username).execute()
    return True, "Password updated."

def reset_password_with_recovery(username: str, recovery_word: str, new_pw: str) -> tuple[bool, str]:
    user = store.get_user(username.strip())
    if not user:
        return False, "No such user."
    if len(new_pw) < 6:
        return False, "New password must be at least 6 characters."
    rec_hash = user.get("recovery_hash")
    if not rec_hash:
        return False, "This account has no recovery word configured."
    if not verify_password((recovery_word or "").strip().lower(), rec_hash):
        return False, "Recovery word is incorrect."
    store.supabase.table("users").update(
        {"password_hash": hash_password(new_pw)}
    ).eq("username", username.strip()).execute()
    return True, "Password reset. You can now log in."

def change_username(old_name: str, new_name: str) -> tuple[bool, str]:
    new_name = new_name.strip()
    if len(new_name) < 3:
        return False, "New username must be at least 3 characters."
    user = store.get_user(old_name)
    if not user:
        return False, "User not found."
    if store.user_exists(new_name):
        return False, "That username is already taken."
    # Create new user row, delete old, update workspace owners
    store.supabase.table("users").insert({
        "username": new_name,
        "password_hash": user["password_hash"],
        "recovery_hash": user.get("recovery_hash", ""),
        "workspace_ids": user.get("workspace_ids", []),
    }).execute()
    store.supabase.table("users").delete().eq("username", old_name).execute()
    for wid in user.get("workspace_ids", []):
        ws = store.get_workspace(wid)
        if ws and ws.get("owner") == old_name:
            ws["owner"] = new_name
            store.save_workspace(ws)
    return True, "Username updated."

def delete_workspace(username: str, ws_id: str) -> tuple[bool, str]:
    ws = store.get_workspace(ws_id)
    if not ws:
        return False, "Workspace not found."
    if ws.get("owner") != username:
        return False, "Only the workspace owner can delete it."
    store.delete_workspace(ws_id, username)
    return True, f"Workspace '{ws.get('name')}' deleted."

def delete_all_user_data(username: str) -> tuple[bool, str]:
    user = store.get_user(username)
    if not user:
        return False, "User not found."
    ws_ids = list(user.get("workspace_ids", []))
    for wid in ws_ids:
        ws = store.get_workspace(wid)
        if ws and ws.get("owner") == username:
            store.delete_workspace(wid, username)
    store.leave_presence(username)
    store.supabase.table("users").delete().eq("username", username).execute()
    return True, f"All data for '{username}' deleted."