"""Brand constants and UI helpers for Arkairos. Streamlit-only."""
import base64
from pathlib import Path
import streamlit as st

GOLD = "#F5A623"
GOLD_LIGHT = "#FFD369"
NAVY = "#0B132B"
NAVY_LIGHT = "#1C2541"

def _svg_b64(path: str = "assets/arkairos_logo.svg") -> str:
    p = Path(path)
    if not p.exists():
        return ""
    return base64.b64encode(p.read_bytes()).decode("utf-8")

def inject_css():
    st.markdown(f"""
    <style>
    .stApp {{
        background: linear-gradient(160deg, {NAVY} 0%, {NAVY_LIGHT} 100%);
    }}
    h1, h2, h3 {{
        color: {GOLD_LIGHT} !important;
        font-family: 'Georgia', serif;
        letter-spacing: 1px;
    }}
    .arkairos-brand {{
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 18px;
        margin: 0.5rem 0 1.2rem 0;
    }}
    .arkairos-brand img {{
        width: 84px;
        height: 84px;
        filter: drop-shadow(0 0 12px rgba(245,166,35,0.35));
    }}
    .arkairos-brand-text {{
        text-align: left;
    }}
    .arkairos-title {{
        font-family: 'Georgia', serif;
        font-size: 2.3rem;
        font-weight: 700;
        letter-spacing: 4px;
        color: {GOLD_LIGHT};
        line-height: 1.1;
        margin: 0;
    }}
    .arkairos-sub {{
        color: {GOLD};
        font-size: 0.78rem;
        letter-spacing: 3px;
        text-transform: uppercase;
        margin-top: 4px;
    }}
    .stTextInput input {{
        background: rgba(255,255,255,0.05);
        color: #fff;
        border: 1px solid {GOLD};
        border-radius: 8px;
    }}
    .stButton button {{
        background: linear-gradient(90deg, {GOLD}, {GOLD_LIGHT});
        color: {NAVY};
        font-weight: 700;
        border: none;
        border-radius: 8px;
        padding: 0.5rem 1.2rem;
    }}
    .stButton button:hover {{
        filter: brightness(1.1);
    }}
    .arkairos-footer {{
        color: rgba(255,255,255,0.35);
        font-size: 0.75rem;
        text-align: center;
        margin-top: 2rem;
    }}
    </style>
    """, unsafe_allow_html=True)

def logo(show_tagline=True):
    b64 = _svg_b64()
    img_tag = (
        f'<img src="data:image/svg+xml;base64,{b64}" alt="Arkairos logo"/>'
        if b64 else ""
    )
    tagline_html = (
        '<div class="arkairos-sub">The origin\'s right moment</div>'
        if show_tagline else ""
    )
    html = (
        '<div class="arkairos-brand">'
        f'{img_tag}'
        '<div class="arkairos-brand-text">'
        '<div class="arkairos-title">ARKAIROS</div>'
        f'{tagline_html}'
        '</div></div>'
    )
    st.markdown(html, unsafe_allow_html=True)

def footer():
    st.markdown(
        "<div class='arkairos-footer'>Arkairos · secure swarm orchestration</div>",
        unsafe_allow_html=True,
    )