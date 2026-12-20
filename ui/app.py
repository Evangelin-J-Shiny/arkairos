import streamlit as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import auth
from ui import brand, dashboard

st.set_page_config(page_title="Arkairos", page_icon="✨", layout="wide")
brand.inject_css()

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "username" not in st.session_state:
    st.session_state.username = None

if not st.session_state.logged_in:
    _, mid, _ = st.columns([1, 2, 1])
    with mid:
        brand.logo()
        st.markdown("---")
        tab_login, tab_register, tab_forgot = st.tabs(["Log in", "Create account", "Forgot password"])

        with tab_login:
            st.subheader("Welcome back")
            u = st.text_input("Username", key="login_user")
            p = st.text_input("Password", type="password", key="login_pass")
            if st.button("Log in", use_container_width=True):
                ok, msg = auth.login(u, p)
                if ok:
                    st.session_state.logged_in = True
                    st.session_state.username = u.strip()
                    st.rerun()
                else:
                    st.error(msg)

        with tab_register:
            st.subheader("Join Arkairos")
            nu = st.text_input("Choose a username", key="reg_user")
            np = st.text_input("Choose a password", type="password", key="reg_pass")
            nr = st.text_input("Recovery word (to reset password later)", key="reg_rec",
                               help="Pick a private word. No email or phone needed.")
            if st.button("Create account", use_container_width=True):
                ok, msg = auth.register(nu, np, recovery_word=nr)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        with tab_forgot:
            st.subheader("Reset password")
            st.caption("Enter your username, recovery word, and new password. No personal data collected.")
            fu = st.text_input("Username", key="fp_user")
            fr = st.text_input("Recovery word", type="password", key="fp_rec")
            fn = st.text_input("New password", type="password", key="fp_new")
            if st.button("Reset password", use_container_width=True):
                ok, msg = auth.reset_password_with_recovery(fu, fr, fn)
                if ok:
                    st.success(msg)
                else:
                    st.error(msg)

        brand.footer()
else:
    brand.logo(show_tagline=False)
    dashboard.render(st.session_state.username)
    brand.footer()