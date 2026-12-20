"""Final Arkairos dashboard: Agents, Tasks, Outputs, Master Console, Live Board, Manager Chat, Prompt Mode."""
import re
import streamlit as st
from core import store, agents, coordinator, chat, executor, auth

def _notify(msg: str, icon: str = "🔔"):
    st.toast(msg, icon=icon)

def _activity_fragment(ws_id: str):
    @st.fragment(run_every=2)
    def _board():
        ws = store.get_workspace(ws_id)
        if not ws:
            return
        online = store.who_is_online()
        names = ", ".join(p["username"] for p in online) or "—"
        st.caption(f"🟢 Online: {names} · auto-refresh 2s")
        tasks = ws.get("tasks", [])
        if not tasks:
            st.caption("No tasks yet.")
        else:
            for t in tasks:
                status = t.get("status", "created")
                who = t.get("assigned_name") or "—"
                out_flag = " · 📦 output ready" if t.get("result") else ""
                st.markdown(f"**{t['title']}** · `{status}` · assigned: **{who}**{out_flag}")
        events = store.get_activity(ws_id)[-8:][::-1]
        if events:
            st.markdown("**Recent activity**")
            for e in events:
                ts = e.get("ts", "")[11:19]
                st.caption(f"`{ts}` [{e.get('kind')}] {e.get('message')}")
    _board()

def _account_settings(username: str):
    with st.expander("⚙️ Account settings"):
        tab_pw, tab_un, tab_del = st.tabs(["Change password", "Change username", "Delete account"])
        with tab_pw:
            old_pw = st.text_input("Current password", type="password", key="cp_old")
            new_pw = st.text_input("New password", type="password", key="cp_new")
            if st.button("Update password", key="cp_btn"):
                ok, msg = auth.change_password(username, old_pw, new_pw)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)
        with tab_un:
            new_un = st.text_input("New username", key="cu_new")
            if st.button("Update username", key="cu_btn"):
                ok, msg = auth.change_username(username, new_un)
                if ok:
                    st.success(msg)
                    st.session_state.username = new_un.strip()
                    st.rerun()
                else:
                    st.error(msg)
        with tab_del:
            st.markdown("#### 🗑️ Danger zone")
            confirm_del = st.checkbox(
                "I understand this permanently deletes my account, workspaces, and activity.",
                key="confirm_del_all",
            )
            if st.button("Delete ALL my data & account", key="del_all_btn"):
                if not confirm_del:
                    st.error("Tick the confirmation box first.")
                else:
                    ok, msg = auth.delete_all_user_data(username)
                    if ok:
                        st.session_state.logged_in = False
                        st.session_state.username = None
                        st.session_state.pop("active_ws", None)
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)

def _extract_prompts(ans: str):
    blocks = re.findall(r"```(?:text|prompt)?\n(.*?)```", ans, re.DOTALL)
    st.session_state.last_manager_prompt = blocks[0].strip() if blocks else ""
    st.session_state.last_external_prompt = blocks[1].strip() if len(blocks) >= 2 else ""

def _render_manager_chat(ws_id: str):
    st.markdown("### 💬 Manager Chat")
    st.caption(
        "Commands: `summary`, `list agents`, `list tasks`, `show output of <task>`, "
        "`edit <task> title=... cap=...`, `bid all`, `award all`, `why did <task> win`, "
        "or any general question. Attach a file below for extra context."
    )
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
    for idx, msg in enumerate(st.session_state.chat_history):
        role = msg["role"]
        if role == "user":
            edit_key = f"editing_chat_{idx}"
            if st.session_state.get(edit_key, False):
                with st.container(border=True):
                    st.caption("✏️ Editing your message")
                    new_text = st.text_area("Edit prompt", value=msg["content"], key=f"edit_text_{idx}")
                    c1, c2 = st.columns([1, 1])
                    with c1:
                        if st.button("💾 Save & resend", key=f"save_edit_{idx}", use_container_width=True):
                            st.session_state.chat_history = st.session_state.chat_history[:idx]
                            st.session_state.chat_history.append({"role": "user", "content": new_text})
                            ans = chat.answer(ws_id, new_text)
                            st.session_state.chat_history.append({"role": "assistant", "content": ans})
                            st.session_state[edit_key] = False
                            st.rerun()
                    with c2:
                        if st.button("Cancel", key=f"cancel_edit_{idx}", use_container_width=True):
                            st.session_state[edit_key] = False
                            st.rerun()
            else:
                with st.chat_message("user"):
                    st.markdown(msg["content"])
                    if msg.get("attachment"):
                        st.caption(f"📎 Attached: {msg['attachment']}")
                    if st.button("✏️ Edit", key=f"edit_btn_{idx}"):
                        st.session_state[edit_key] = True
                        st.rerun()
        else:
            with st.chat_message("assistant"):
                st.markdown(msg["content"])

    uploaded_chat = st.file_uploader(
        "📎 Attach file for Manager context (.txt, .md, .csv, .json)",
        type=["txt", "md", "csv", "json"],
        key="chat_file_uploader",
    )
    chat_brief = ""
    chat_attach_name = None
    if uploaded_chat is not None:
        try:
            chat_brief = uploaded_chat.getvalue().decode("utf-8", errors="ignore")[:2000]
            chat_attach_name = uploaded_chat.name
            st.caption(f"Attached: **{chat_attach_name}** ({len(chat_brief)} chars) — will be sent with your next message.")
        except Exception:
            st.warning("Could not decode uploaded file as text.")

    if q := st.chat_input("Ask Manager AI: summary, outputs, edits, bulk actions, or any question...", key="manager_chat_input"):
        full_prompt = q
        if chat_brief:
            full_prompt = f"{q}\n\n[Attached file: {chat_attach_name}]\n{chat_brief}"
        st.session_state.chat_history.append({"role": "user", "content": q, "attachment": chat_attach_name})
        ans = chat.answer(ws_id, full_prompt)
        st.session_state.chat_history.append({"role": "assistant", "content": ans})
        st.rerun()

def _render_prompt_mode(ws_id: str):
    st.markdown("### 🧠 Prompt Mode — Prompt Coach")
    st.caption(
        "A separate AI assistant for conversation & strategy. Tell your story or idea, attach a brief if needed, "
        "and get **two exact engineered prompts**: one for **Manager Chat**, one for **external LLMs**."
    )
    if "prompt_history" not in st.session_state:
        st.session_state.prompt_history = []
    if "last_manager_prompt" not in st.session_state:
        st.session_state.last_manager_prompt = ""
    if "last_external_prompt" not in st.session_state:
        st.session_state.last_external_prompt = ""

    for idx, msg in enumerate(st.session_state.prompt_history):
        role = msg["role"]
        if role == "user":
            edit_key = f"editing_prompt_{idx}"
            if st.session_state.get(edit_key, False):
                with st.container(border=True):
                    st.caption("✏️ Editing your story / prompt")
                    new_text = st.text_area("Edit text", value=msg["content"], key=f"pe_text_{idx}", height=120)
                    c1, c2 = st.columns([1, 1])
                    with c1:
                        if st.button("💾 Save & resend", key=f"pe_save_{idx}", use_container_width=True):
                            st.session_state.prompt_history = st.session_state.prompt_history[:idx]
                            st.session_state.prompt_history.append({"role": "user", "content": new_text})
                            ans = chat.prompt_coach_answer(ws_id, new_text)
                            st.session_state.prompt_history.append({"role": "assistant", "content": ans})
                            _extract_prompts(ans)
                            st.session_state[edit_key] = False
                            st.rerun()
                    with c2:
                        if st.button("Cancel", key=f"pe_cancel_{idx}", use_container_width=True):
                            st.session_state[edit_key] = False
                            st.rerun()
            else:
                with st.chat_message("user"):
                    st.markdown(msg["content"])
                    if msg.get("attachment"):
                        st.caption(f"📎 Attached: {msg['attachment']}")
                    if st.button("✏️ Edit", key=f"pe_edit_{idx}"):
                        st.session_state[edit_key] = True
                        st.rerun()
        else:
            with st.chat_message("assistant"):
                st.markdown(msg["content"])

    if st.session_state.last_manager_prompt:
        with st.expander("🎯 Manager Chat Prompt (copy or send directly)", expanded=True):
            st.code(st.session_state.last_manager_prompt, language="text")
            if st.button("📤 Send this prompt to Manager Chat", key="send_to_manager"):
                st.session_state.chat_history = st.session_state.get("chat_history", [])
                st.session_state.chat_history.append({"role": "user", "content": st.session_state.last_manager_prompt})
                ans = chat.answer(ws_id, st.session_state.last_manager_prompt)
                st.session_state.chat_history.append({"role": "assistant", "content": ans})
                st.toast("Sent to Manager Chat — open 💬 Manager Chat tab to see the reply.", icon="📤")
                st.rerun()

    if st.session_state.last_external_prompt:
        with st.expander("🌐 External LLM Prompt (copy into Gemini / ChatGPT / Claude / local)", expanded=True):
            st.code(st.session_state.last_external_prompt, language="text")
            st.caption("Select the text above and copy — works with any external LLM.")

    uploaded = st.file_uploader(
        "📎 Attach brief/file for Prompt Coach (.txt, .md, .csv, .json)",
        type=["txt", "md", "csv", "json"],
        key="prompt_file_uploader",
    )
    brief_text = ""
    attach_name = None
    if uploaded is not None:
        try:
            brief_text = uploaded.getvalue().decode("utf-8", errors="ignore")[:2000]
            attach_name = uploaded.name
            st.caption(f"Attached: **{attach_name}** ({len(brief_text)} chars) — will be sent with your next message.")
        except Exception:
            st.warning("Could not decode uploaded file as text.")

    if q := st.chat_input("Tell your story, idea, or ask for exact prompts...", key="prompt_mode_input"):
        st.session_state.prompt_history.append({"role": "user", "content": q, "attachment": attach_name})
        ans = chat.prompt_coach_answer(ws_id, q, attachment_name=attach_name or "", attachment_text=brief_text)
        st.session_state.prompt_history.append({"role": "assistant", "content": ans})
        _extract_prompts(ans)
        st.rerun()

def _render_outputs_vault(ws: dict):
    st.markdown("### 📦 Outputs Vault")
    st.caption("All exact deliverables produced by AI agents and humans in one clean place.")
    tasks_with_output = [t for t in ws.get("tasks", []) if t.get("result")]
    if not tasks_with_output:
        st.info("No outputs generated yet. Award and execute tasks first — outputs will appear here automatically.")
        return
    col1, col2 = st.columns([2, 1])
    with col1:
        search = st.text_input("🔍 Search outputs (title, agent, content)", key="vault_search")
    with col2:
        status_filter = st.selectbox("Filter by status", ["All", "done", "pending_review", "in_progress"], key="vault_status")
    filtered = []
    for t in tasks_with_output:
        if status_filter != "All" and t.get("status") != status_filter:
            continue
        blob = f"{t['title']} {t.get('assigned_name') or ''} {t['result']}".lower()
        if search and search.lower() not in blob:
            continue
        filtered.append(t)
    if not filtered:
        st.warning("No outputs match your filter.")
        return
    labels = {f"{t['title']} — {t.get('assigned_name') or 'unknown'} ({len(t['result'])} chars)": t["id"] for t in filtered}
    selected_label = st.selectbox("Select an output to read", list(labels.keys()), key="vault_select")
    task_id = labels[selected_label]
    task = next((t for t in filtered if t["id"] == task_id), None)
    if not task:
        return
    c1, c2, c3 = st.columns([3, 1, 1])
    with c1:
        st.markdown(f"#### {task['title']}")
        st.caption(
            f"Agent: **{task.get('assigned_name') or 'unknown'}** · "
            f"Status: `{task.get('status')}` · "
            f"Capability: `{task.get('capability_needed') or '—'}` · "
            f"Task ID: `{task['id']}`"
        )
    with c2:
        st.download_button(
            "⬇️ Download .txt",
            data=task["result"],
            file_name=f"arkairos_output_{task['id']}.txt",
            mime="text/plain",
            key=f"dl_{task['id']}",
            use_container_width=True,
        )
    with c3:
        st.caption(f"{len(task['result'])} chars")
    if task.get("description"):
        st.caption(f"Task description: {task['description']}")
    if task.get("success_criteria"):
        st.caption(f"Success criteria: {task['success_criteria']}")
    qc = task.get("quality") or {}
    if qc.get("reason"):
        st.caption(f"AI quality check: {'PASS' if qc.get('passed') else 'FAIL'} ({qc.get('score', 0):.2f}) — {qc.get('reason')}")
    st.text_area("Exact Agent Output (select all / copy)", value=task["result"], height=420, key=f"vault_out_{task['id']}")

def _render_master_console(ws: dict, ws_id: str):
    st.markdown("### 👑 Master Console")
    master = ws.get("master", {"kind": "human", "name": "Human Master"})
    goal = ws.get("goal", {})
    st.caption(f"Master: **{master.get('name', 'Human Master')}** ({master.get('kind', 'human')}) · Goal status: `{goal.get('status', 'active')}`")

    pending = [t for t in ws.get("tasks", []) if t.get("status") == "pending_review"]
    st.markdown(f"#### ⏳ Pending review ({len(pending)})")
    if not pending:
        st.caption("No outputs waiting for review.")
    else:
        for t in pending:
            with st.container(border=True):
                st.markdown(f"**{t['title']}** · assigned: **{t.get('assigned_name') or '—'}**")
                if t.get("description"):
                    st.caption(f"Description: {t['description']}")
                if t.get("success_criteria"):
                    st.caption(f"Success criteria: {t['success_criteria']}")
                if t.get("result"):
                    st.text_area("Output preview", value=t["result"], height=160, key=f"rev_{t['id']}", disabled=True)
                qc = t.get("quality") or {}
                if qc.get("reason"):
                    badge = "✅ PASS" if qc.get("passed") else "❌ FAIL"
                    st.info(f"AI quality check: {badge} (score {qc.get('score', 0):.2f}) — {qc.get('reason')}")
                c0, c1, c2 = st.columns([1, 1, 2])
                with c0:
                    if st.button("🔍 AI check", key=f"qchk_{t['id']}", use_container_width=True):
                        ok, msg, _ = coordinator.ai_quality_check(ws_id, t["id"])
                        if ok:
                            _notify("AI quality check done", "🔍")
                            st.rerun()
                        else:
                            st.error(msg)
                with c1:
                    if st.button("✅ Approve", key=f"appr_{t['id']}", use_container_width=True):
                        ok, msg = coordinator.approve_task(ws_id, t["id"])
                        if ok:
                            _notify(msg, "✅")
                            st.rerun()
                        else:
                            st.error(msg)
                with c2:
                    if st.button("❌ Reject & re-bid", key=f"rej_{t['id']}", use_container_width=True):
                        ok, msg = coordinator.reject_task(ws_id, t["id"])
                        if ok:
                            _notify(msg, "❌")
                            st.rerun()
                        else:
                            st.error(msg)

    st.markdown("#### 🚧 Blocked / Rejected tasks")
    blocked = [t for t in ws.get("tasks", []) if t.get("status") == "blocked"]
    rejected = [t for t in ws.get("tasks", []) if t.get("approval") == "rejected"]
    if not blocked and not rejected:
        st.caption("None.")
    else:
        for t in blocked:
            deps = ", ".join(t.get("depends_on", []))
            st.caption(f"⛔ {t['title']} — waiting on: {deps or '—'}")
        for t in rejected:
            reasons = "; ".join(t.get("rejected_reasons", []))
            st.caption(f"❌ {t['title']} — rejected: {reasons or '—'}")

    all_tasks = ws.get("tasks", [])
    if all_tasks and all(t.get("status") == "done" for t in all_tasks):
        st.success("All tasks are approved and done. Goal ready for final summary.")
        if not goal.get("final_summary"):
            if st.button("📝 Generate final goal summary", key="gen_goal_summary"):
                ok, msg = coordinator.generate_final_goal_summary(ws_id)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)
        else:
            st.markdown("**Final Goal Summary:**")
            st.text_area("Final Summary", value=goal.get("final_summary", ""), height=160, key="final_summary_view")

def render(username: str):
    ws_id = st.session_state.get("active_ws")
    store.heartbeat(username, ws_id)

    col1, col2, col3 = st.columns([4, 1, 1])
    with col1:
        st.markdown(f"### Welcome, **{username}**")
    with col2:
        online = store.who_is_online()
        st.markdown(f"🟢 **{len(online)} online**")
    with col3:
        if st.button("Log out", use_container_width=True):
            store.leave_presence(username)
            st.session_state.logged_in = False
            st.session_state.username = None
            st.session_state.pop("active_ws", None)
            st.rerun()

    _account_settings(username)
    st.divider()

    workspaces = store.list_user_workspaces(username)

    with st.sidebar:
        st.markdown("### Workspaces")
        if workspaces:
            names = {f"{w['name']} ({w['mode'].upper()})": w["id"] for w in workspaces}
            current_id = st.session_state.get("active_ws")
            ids = list(names.values())
            idx = ids.index(current_id) if current_id in ids else 0
            selected_label = st.radio("Active workspace", list(names.keys()), index=idx, label_visibility="collapsed")
            st.session_state.active_ws = names[selected_label]
        else:
            st.caption("No workspaces yet.")

        st.divider()
        st.markdown("### ➕ New workspace")
        with st.form("create_ws_form", clear_on_submit=False):
            ws_name = st.text_input("Name", placeholder="Marketing Launch")
            ws_desc = st.text_input("Description (optional)")
            ws_mode = st.selectbox("Mode", ["hybrid", "ai", "human"])
            if st.form_submit_button("Create workspace", use_container_width=True):
                ok, msg, _ = agents.create_workspace(username, ws_name, ws_desc, ws_mode)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

        st.divider()
        st.markdown("### 🎬 Demo Controls")
        if st.button("🌱 Seed Demo Workspace", use_container_width=True, key="seed_demo_btn"):
            ok, msg, ws_d = coordinator.seed_demo_workspace(username)
            if ok and ws_d:
                st.session_state.active_ws = ws_d["id"]
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)
        if st.button("🧹 Reset Demo Data (All)", use_container_width=True, key="reset_demo_btn"):
            user = store.get_user(username)
            if user:
                for wid in list(user.get("workspace_ids", [])):
                    store.delete_workspace(wid, username)
            st.session_state.pop("active_ws", None)
            st.success("All demo workspaces cleared.")
            st.rerun()

        st.divider()
        online = store.who_is_online()
        st.markdown("### 🟢 Online")
        if online:
            for p in online:
                st.caption(f"• {p['username']}")
        else:
            st.caption("No one online.")

    if not workspaces:
        st.info("👈 Create or seed a workspace from the sidebar to get started.")
        return

    ws_id = st.session_state.get("active_ws")
    ws = store.get_workspace(ws_id) if ws_id else None
    if not ws:
        st.warning("Select a workspace.")
        return

    store.heartbeat(username, ws_id)

    c1, c2, c3 = st.columns([3, 1, 1])
    with c1:
        st.markdown(f"## {ws['name']}")
        if ws.get("description"):
            st.caption(ws["description"])
    with c2:
        st.markdown(
            f"<div style='text-align:right; color:#F5A623; font-weight:700; letter-spacing:2px;'>"
            f"MODE: {ws['mode'].upper()}</div>",
            unsafe_allow_html=True,
        )
    with c3:
        if st.button("🗑️ Delete workspace", key="del_ws_btn", use_container_width=True):
            st.session_state["confirm_del_ws"] = not st.session_state.get("confirm_del_ws", False)
        if st.session_state.get("confirm_del_ws", False):
            st.warning("Delete this workspace permanently?")
            dc1, dc2 = st.columns(2)
            with dc1:
                if st.button("Yes, delete", key="del_ws_yes", use_container_width=True):
                    ok, msg = auth.delete_workspace(username, ws["id"])
                    if ok:
                        st.session_state.pop("active_ws", None)
                        st.session_state["confirm_del_ws"] = False
                        st.success(msg)
                        st.rerun()
                    else:
                        st.error(msg)
            with dc2:
                if st.button("Cancel", key="del_ws_no", use_container_width=True):
                    st.session_state["confirm_del_ws"] = False
                    st.rerun()

    mode_choice = st.radio("Workspace mode", ["hybrid", "ai", "human"],
                           index=["hybrid", "ai", "human"].index(ws["mode"]),
                           horizontal=True, key=f"mode_{ws['id']}")
    if mode_choice != ws["mode"]:
        ok, msg = agents.update_mode(ws["id"], mode_choice)
        if ok:
            st.rerun()

    with st.expander("⚖️ Bidding weights (utility scoring)"):
        w = coordinator.get_weights(ws)
        wc1, wc2, wc3 = st.columns(3)
        with wc1:
            w_cap = st.slider("Capability", 0.0, 1.0, float(w["capability"]), 0.01, key=f"wcap_{ws['id']}")
            w_load = st.slider("Load penalty", 0.0, 1.0, float(w["load"]), 0.01, key=f"wload_{ws['id']}")
        with wc2:
            w_rel = st.slider("Reliability", 0.0, 1.0, float(w["reliability"]), 0.01, key=f"wrel_{ws['id']}")
            w_eta = st.slider("ETA speed", 0.0, 1.0, float(w["eta"]), 0.01, key=f"weta_{ws['id']}")
        with wc3:
            w_conf = st.slider("Confidence", 0.0, 1.0, float(w["confidence"]), 0.01, key=f"wconf_{ws['id']}")
        if st.button("Save weights", key="save_weights_btn"):
            ok, msg = coordinator.set_weights(ws["id"], {
                "capability": w_cap, "load": w_load, "reliability": w_rel, "eta": w_eta, "confidence": w_conf,
            })
            if ok:
                st.success(msg)
                st.rerun()
            else:
                st.error(msg)

    st.divider()

    tab_agents, tab_tasks, tab_outputs, tab_master, tab_live, tab_mchat, tab_pmode = st.tabs(
        [
            "🧑‍🤝‍🧑 Agents",
            "📋 Tasks & Bidding",
            "📦 Outputs Vault",
            "👑 Master Console",
            "📡 Live Board",
            "💬 Manager Chat",
            "🧠 Prompt Mode",
        ]
    )

    # ---------- AGENTS TAB ----------
    with tab_agents:
        st.markdown("### 🧹 Danger / Reset controls")
        dcol1, dcol2, dcol3 = st.columns(3)
        with dcol1:
            if st.button("🗑️ Delete ALL tasks & bids", use_container_width=True, key="del_all_tasks"):
                ok, msg = coordinator.delete_all_tasks(ws["id"])
                if ok:
                    _notify(msg, "🗑️")
                    st.rerun()
                else:
                    st.error(msg)
        with dcol2:
            if st.button("🧹 Delete ALL agents", use_container_width=True, key="del_all_agents"):
                ok, msg = agents.clear_all_agents(ws["id"])
                if ok:
                    _notify(msg, "🧹")
                    st.rerun()
                else:
                    st.error(msg)
        with dcol3:
            if st.button("🔥 Full workspace wipe", use_container_width=True, key="full_wipe"):
                ok, msg = coordinator.full_workspace_wipe(ws["id"])
                if ok:
                    _notify(msg, "🔥")
                    st.rerun()
                else:
                    st.error(msg)
        st.divider()

        agent_list = ws.get("agents", [])
        if not agent_list:
            st.caption("No agents registered yet. Add one below.")
        else:
            for a in agent_list:
                icon = "🤖" if a["kind"] == "ai" else "🧑"
                caps = ", ".join(a.get("capabilities", [])) or "—"
                c1, c2, c3 = st.columns([4, 3, 2])
                with c1:
                    st.markdown(f"{icon} **{a['name']}** · `{a['provider']}`")
                    st.caption(f"Capabilities: {caps}")
                    if a.get("endpoint"):
                        st.caption(f"URL: `{a['endpoint']}`")
                        if st.button("🔌 Test connection", key=f"test_{a['id']}"):
                            from core.llm import get_provider
                            try:
                                p = get_provider("custom", endpoint=a["endpoint"])
                                ok_t, msg_t = p.test_connection()
                                if ok_t:
                                    st.success(msg_t)
                                else:
                                    st.error(msg_t)
                            except Exception as e:
                                st.error(str(e))
                with c2:
                    st.caption(f"Status: {a.get('status', 'available')} · Reliability: {a.get('reliability', 0.9)}")
                with c3:
                    bcol1, bcol2 = st.columns(2)
                    with bcol1:
                        if st.button("✏️ Edit", key=f"edit_{a['id']}", use_container_width=True):
                            st.session_state[f"editing_{a['id']}"] = not st.session_state.get(f"editing_{a['id']}", False)
                    with bcol2:
                        if st.button("Remove", key=f"rm_{a['id']}", use_container_width=True):
                            ok, msg = agents.remove_agent(ws["id"], a["id"])
                            if ok:
                                st.rerun()
                            else:
                                st.error(msg)

                if st.session_state.get(f"editing_{a['id']}", False):
                    with st.form(f"edit_agent_{a['id']}"):
                        st.markdown(f"**Edit agent: {a['name']}**")
                        e_name = st.text_input("Agent name", value=a["name"], key=f"en_{a['id']}")
                        e_kind = st.selectbox("Kind", ["ai", "human"], index=0 if a["kind"] == "ai" else 1, key=f"ek_{a['id']}")
                        if e_kind == "ai":
                            provs = ["gemini", "custom"]
                            idx = provs.index(a["provider"]) if a["provider"] in provs else 0
                            e_prov = st.selectbox("AI Connection", provs, index=idx, key=f"ep_{a['id']}")
                            e_endpoint = a.get("endpoint", "") if e_prov == "custom" else ""
                            if e_prov == "custom":
                                e_endpoint = st.text_input("Local / Custom AI URL", value=a.get("endpoint", ""), key=f"eu_{a['id']}")
                        else:
                            e_prov = "human"
                            e_endpoint = ""
                        e_caps = st.text_input("Capabilities (comma-separated)", value=", ".join(a.get("capabilities", [])), key=f"ec_{a['id']}")
                        c_save, c_cancel = st.columns(2)
                        with c_save:
                            if st.form_submit_button("Save changes", use_container_width=True):
                                caps_list = [c.strip() for c in e_caps.split(",") if c.strip()]
                                ok, msg = agents.update_agent(ws["id"], a["id"], e_name, e_kind, e_prov, caps_list, endpoint=e_endpoint)
                                if ok:
                                    st.session_state[f"editing_{a['id']}"] = False
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)
                        with c_cancel:
                            if st.form_submit_button("Cancel", use_container_width=True):
                                st.session_state[f"editing_{a['id']}"] = False
                                st.rerun()
                st.divider()

        st.markdown("### ➕ Register Agent")
        with st.form("add_agent_form", clear_on_submit=False):
            a_name = st.text_input("Agent name", placeholder="Gemini Analyst / Local LLM / Priya")
            a_kind = st.selectbox("Kind", ["ai", "human"])
            if a_kind == "ai":
                a_prov = st.selectbox("AI Connection", ["gemini", "custom"], help="Gemini = built-in cloud. Custom = local/custom URL.")
                a_endpoint = ""
                if a_prov == "custom":
                    a_endpoint = st.text_input("Local / Custom AI URL", placeholder="http://localhost:11434/api/generate")
            else:
                a_prov = "human"
                a_endpoint = ""
            a_caps = st.text_input("Capabilities (comma-separated)", placeholder="research, copywriting, design")
            if st.form_submit_button("Register agent", use_container_width=True):
                caps_list = [c.strip() for c in a_caps.split(",") if c.strip()]
                ok, msg = agents.add_agent(ws["id"], a_name, a_kind, a_prov, caps_list, endpoint=a_endpoint)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

    # ---------- TASKS TAB ----------
    with tab_tasks:
        st.markdown("### 🎯 Goal → Decompose (with optional brief upload)")
        uploaded = st.file_uploader("Upload brief (.txt, .md, .csv, .json)", type=["txt", "md", "csv", "json"], key="brief_uploader")
        brief_text = ""
        if uploaded is not None:
            try:
                brief_text = uploaded.getvalue().decode("utf-8", errors="ignore")[:2000]
                st.caption(f"Loaded brief: **{uploaded.name}** ({len(brief_text)} chars)")
            except Exception:
                st.warning("Could not decode uploaded file as text.")

        with st.form("goal_form", clear_on_submit=False):
            goal = st.text_input("What do you want to achieve?", placeholder="Launch our new product")
            if st.form_submit_button("Decompose goal", use_container_width=True):
                ok, msg, _ = coordinator.decompose_goal(ws["id"], goal, brief=brief_text)
                if ok:
                    st.success(msg)
                    st.rerun()
                else:
                    st.error(msg)

        st.divider()
        bcol1, bcol2 = st.columns(2)
        with bcol1:
            if st.button("⚡ Run bidding on ALL ready tasks", use_container_width=True):
                ok, msg = coordinator.bulk_bid(ws["id"])
                _notify(msg, "🔵")
                st.rerun()
        with bcol2:
            if st.button("🏆 Award ALL bidding tasks", use_container_width=True):
                ok, msg = coordinator.bulk_award(ws["id"])
                _notify(msg, "🏆")
                st.rerun()

        if st.button("🗑️ Delete ALL tasks & bids (clean slate)", use_container_width=True, key="del_tasks_tab"):
            ok, msg = coordinator.delete_all_tasks(ws["id"])
            if ok:
                _notify(msg, "🗑️")
                st.rerun()
            else:
                st.error(msg)

        st.divider()
        st.markdown("### 📋 Task Board")
        tasks = ws.get("tasks", [])
        if not tasks:
            st.caption("No tasks yet. Decompose a goal above.")
        else:
            for t in tasks:
                status = t.get("status", "created")
                badge = {
                    "created": "🟡 created", "blocked": "⛔ blocked", "bidding": "🔵 bidding",
                    "assigned": "🟢 assigned", "in_progress": "🟠 in progress",
                    "pending_review": "🟣 pending review", "done": "✅ done", "rejected": "❌ rejected",
                }.get(status, status)

                with st.container(border=True):
                    c1, c2 = st.columns([4, 1])
                    with c1:
                        st.markdown(f"**{t['title']}**  ·  `{badge}` · `id:{t['id']}`")
                        if t.get("capability_needed"):
                            st.caption(f"Capability: `{t['capability_needed']}`")
                        if t.get("description"):
                            st.caption(f"Description: {t['description']}")
                        if t.get("success_criteria"):
                            st.caption(f"Success criteria: {t['success_criteria']}")
                        if t.get("depends_on"):
                            st.caption(f"Depends on: {', '.join(t.get('depends_on', []))}")
                        if t.get("assigned_name"):
                            st.caption(f"Assigned to: **{t['assigned_name']}**")

                        if status == "blocked":
                            st.warning("⛔ Blocked — waiting for dependencies to finish.")
                        if status == "pending_review":
                            st.info("🟣 Output ready — Master review required in 👑 Master Console.")
                        if t.get("result"):
                            st.caption("📦 Output ready — view it cleanly in the **📦 Outputs Vault** tab.")

                    with c2:
                        if status in ("created", "bidding"):
                            if st.button("Run bidding", key=f"bid_{t['id']}", use_container_width=True):
                                ok, msg = coordinator.generate_bids(ws["id"], t["id"])
                                if ok:
                                    _notify(msg, "🔵")
                                    st.rerun()
                                else:
                                    st.error(msg)

                    with st.expander("✏️ Edit task details"):
                        with st.form(f"edit_task_{t['id']}"):
                            et_title = st.text_input("Title", value=t["title"], key=f"ett_{t['id']}")
                            et_cap = st.text_input("Capability", value=t.get("capability_needed", ""), key=f"etc_{t['id']}")
                            et_crit = st.text_input("Success criteria", value=t.get("success_criteria", ""), key=f"etcr_{t['id']}")
                            et_desc = st.text_area("Description / brief", value=t.get("description", ""), key=f"etd_{t['id']}")
                            if st.form_submit_button("Save task changes", use_container_width=True):
                                ok, msg = coordinator.edit_task(ws["id"], t["id"], title=et_title, description=et_desc, capability=et_cap, success_criteria=et_crit)
                                if ok:
                                    st.success(msg)
                                    st.rerun()
                                else:
                                    st.error(msg)

                bids = t.get("bids", [])
                if bids:
                    if any(not b.get("score") for b in bids):
                        coordinator.score_all_bids(ws["id"], t["id"])
                        ws = store.get_workspace(ws["id"])
                        bids = next((x.get("bids", []) for x in ws.get("tasks", []) if x["id"] == t["id"]), bids)

                    st.markdown("**Bids (sorted by utility score):**")
                    for idx, b in enumerate(bids, start=1):
                        st.markdown(f"{idx}. **{b['agent_name']}** — score `{b.get('score', 0):.4f}` | cap `{b.get('capability_match')}` | load `{b.get('load')}` | rel `{b.get('reliability')}` | eta `{b.get('eta_minutes')}m` | conf `{b.get('confidence')}`")
                    if status == "bidding":
                        if st.button("🏆 Award to top bid", key=f"award_{t['id']}", use_container_width=True):
                            ok, msg = coordinator.award_task(ws["id"], t["id"])
                            if ok:
                                st.success(msg)
                                st.rerun()
                            else:
                                st.error(msg)

                if status in ("assigned", "in_progress"):
                    if st.button("▶ Execute Task", key=f"exec_{t['id']}", use_container_width=True):
                        ok, msg, out = executor.execute_task(ws["id"], t["id"])
                        if ok:
                            _notify(msg, "⚡")
                            st.rerun()
                        else:
                            st.error(msg)

                if status == "in_progress":
                    human_note = st.text_area("Deliverable / completion note", key=f"hnote_{t['id']}", height=120)
                    if st.button("📤 Submit for Master review", key=f"submit_{t['id']}", use_container_width=True):
                        ok, msg = coordinator.mark_pending_review(ws["id"], t["id"], result=human_note)
                        if ok:
                            st.rerun()
                        else:
                            st.error(msg)

                if status == "pending_review":
                    if st.button("✅ Approve (Master)", key=f"appr_task_{t['id']}", use_container_width=True):
                        ok, msg = coordinator.approve_task(ws["id"], t["id"])
                        if ok:
                            st.rerun()
                        else:
                            st.error(msg)

    # ---------- OUTPUTS VAULT TAB ----------
    with tab_outputs:
        _render_outputs_vault(ws)

    # ---------- MASTER CONSOLE TAB ----------
    with tab_master:
        _render_master_console(ws, ws["id"])

    # ---------- LIVE BOARD TAB ----------
    with tab_live:
        st.markdown("### 📡 Live Board")
        _activity_fragment(ws["id"])

    # ---------- MANAGER CHAT TAB ----------
    with tab_mchat:
        _render_manager_chat(ws["id"])

    # ---------- PROMPT MODE TAB ----------
    with tab_pmode:
        _render_prompt_mode(ws["id"])

    st.divider()