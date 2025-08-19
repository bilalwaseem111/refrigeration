# app.py
"""
Refrigeration Cycle Visualizer — Light Theme, Plotly + CoolProp
Save as app.py and run: streamlit run app.py

Dependencies:
  pip install streamlit plotly pandas CoolProp
"""

import io
import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from CoolProp.CoolProp import PropsSI

# ---------------- Page config ----------------
st.set_page_config(page_title="Refrigeration Cycle Visualizer", page_icon="❄️", layout="wide")

# ---------------- Light Theme CSS + Animations ----------------
st.markdown(
    """
    <style>
    :root{
      --bg: #fbfdff;
      --panel: #ffffff;
      --ink: #153243;
      --muted: #576b7a;
      --accent1: #ff6b6b;
      --accent2: #ff9a8b;
      --card: #f6f9fc;
    }
    [data-testid="stAppViewContainer"]{ background: linear-gradient(180deg,var(--bg), #eef6fb 70%); color:var(--ink); }
    section[data-testid="stSidebar"] { background: linear-gradient(180deg,#ffffff,#f7fbff); border-right:1px solid #e6eef6; }
    .app-card{ background:var(--card); border:1px solid #edf4fb; border-radius:12px; padding:12px; }
    .big-title{
      font-size: clamp(44px, 6vw, 56px);
      font-weight: 900;
      color: #c62828;
      text-align: center;
      margin: 8px 0 6px 0;
      letter-spacing: 0.6px;
      animation: pulseTitle 2.4s ease-in-out infinite;
      -webkit-background-clip: text;
    }
    @keyframes pulseTitle{
      0%{ text-shadow: 0 0 0 rgba(198,40,40,0.0); transform: translateY(0); }
      50%{ text-shadow: 0 6px 20px rgba(198,40,40,0.12); transform: translateY(-2px); }
      100%{ text-shadow: 0 0 0 rgba(198,40,40,0.0); transform: translateY(0); }
    }
    .subtitle{ color:var(--muted); text-align:center; margin-bottom:10px; }
    .stButton>button{
      background: linear-gradient(90deg,var(--accent1),var(--accent2));
      color:white; border-radius:10px; padding:8px 14px; border: none; font-weight:700;
      box-shadow: 0 8px 20px rgba(255,107,107,0.12); transition: transform .12s ease, box-shadow .15s ease;
    }
    .stButton>button:hover{ transform: translateY(-2px) scale(1.02); box-shadow: 0 14px 28px rgba(255,107,107,0.18); }
    .metric-card { background: white; border-radius:10px; padding:10px; border:1px solid #eef6fb; text-align:center; }
    .small{ color:var(--muted); font-size:13px; }
    .footer{ text-align:center; color:var(--muted); margin-top:14px; font-weight:700; }
    </style>
    """,
    unsafe_allow_html=True,
)

# ---------------- Header ----------------
st.markdown("<div class='big-title'>Refrigeration Cycle Visualizer</div>", unsafe_allow_html=True)
st.markdown("<div class='subtitle'>Interactive T–s diagram with cycle variations </div>", unsafe_allow_html=True)

# ---------------- Sidebar Controls ----------------
with st.sidebar:
    st.header("Controls")
    refrigerant = st.selectbox("Working fluid (CoolProp)", ["R134a", "R410A", "R22", "R32", "R717"], index=0)
    Tevap_C = st.slider("Evaporator Sat. Temp (°C)", -30, 15, 5, 1)
    Tcond_C = st.slider("Condenser Sat. Temp (°C)", 25, 65, 40, 1)
    superheat_K = st.slider("Superheat (K)", 0, 20, 6, 1)
    subcool_K = st.slider("Subcooling (K)", 0, 20, 6, 1)
    eta_isentropic = st.slider("Compressor Isentropic Efficiency", 0.60, 1.00, 0.82, 0.01)

    st.markdown("---")
    st.markdown("**Top Features**")
    st.write("1. Accurate T–s (real properties via CoolProp)")
    st.write("2. Cycle variations (superheat/subcool/efficiency)")
    st.write("3. Live performance metrics (COP, Qin, Win, Qout)")
    st.write("4. Export state table (CSV) & settings (JSON)")
    st.write("5. Interactive mind-map flow (no external graphviz)")

    if st.button("Reset to defaults"):
        st.experimental_rerun()

# ---------------- Safety: adjust near triple/critical ----------------
try:
    Tcrit = PropsSI("Tcrit", refrigerant)
    Ttrip = PropsSI("Ttriple", refrigerant)
except Exception:
    # If CoolProp can't provide critical/triple (rare), set wide safe bounds
    Tcrit = 1000.0
    Ttrip = 0.0

# Convert to Kelvin
Tevap_K = Tevap_C + 273.15
Tcond_K = Tcond_C + 273.15

# Keep condenser below critical (for subcritical V-C cycles)
warnings = []
if Tcond_K >= Tcrit - 0.1:
    old = Tcond_C
    Tcond_K = float(Tcrit - 2.0)
    Tcond_C = Tcond_K - 273.15
    warnings.append(f"Condenser temp reduced from {old:.1f}°C to {Tcond_C:.1f}°C (near critical for {refrigerant}).")
if Tevap_K <= Ttrip + 0.05:
    old = Tevap_C
    Tevap_K = float(Ttrip + 1.0)
    Tevap_C = Tevap_K - 273.15
    warnings.append(f"Evaporator temp raised from {old:.1f}°C to {Tevap_C:.1f}°C (above triple point).")
for w in warnings:
    st.warning(w)

# ---------------- Thermodynamic Computation ----------------
def compute_cycle(ref, TevapK, TcondK, SH, SC, eta_iso):
    # Pressures at saturation
    p_evap = PropsSI("P", "T", TevapK, "Q", 1, ref)
    p_cond = PropsSI("P", "T", TcondK, "Q", 0, ref)

    # State 1: Evaporator outlet (superheated vapor)
    T1K = TevapK + SH
    h1 = PropsSI("H", "T", T1K, "P", p_evap, ref)
    s1 = PropsSI("S", "T", T1K, "P", p_evap, ref)

    # State 2: Compressor outlet (real, using isentropic efficiency)
    h2s = PropsSI("H", "P", p_cond, "S", s1, ref)  # isentropic enthalpy at cond P
    h2 = h1 + (h2s - h1) / max(eta_iso, 1e-6)
    T2K = PropsSI("T", "P", p_cond, "H", h2, ref)
    s2 = PropsSI("S", "P", p_cond, "H", h2, ref)

    # State 3: Condenser outlet (subcooled liquid)
    T3K = max(Ttrip + 0.5, TcondK - SC)
    h3 = PropsSI("H", "T", T3K, "P", p_cond, ref)
    s3 = PropsSI("S", "T", T3K, "P", p_cond, ref)

    # State 4: Expansion (isenthalpic)
    h4 = h3
    T4K = PropsSI("T", "P", p_evap, "H", h4, ref)
    s4 = PropsSI("S", "P", p_evap, "H", h4, ref)
    try:
        x4 = PropsSI("Q", "P", p_evap, "H", h4, ref)
    except Exception:
        x4 = np.nan

    # Performance
    q_in = h1 - h4
    w_in = h2 - h1
    q_out = h2 - h3
    COP = q_in / w_in if w_in > 0 else np.nan

    states = {
        1: {"T_C": T1K - 273.15, "P_bar": p_evap / 1e5, "h_kJkg": h1 / 1000, "s_kJkgK": s1 / 1000, "x": np.nan},
        2: {"T_C": T2K - 273.15, "P_bar": p_cond / 1e5, "h_kJkg": h2 / 1000, "s_kJkgK": s2 / 1000, "x": np.nan},
        3: {"T_C": T3K - 273.15, "P_bar": p_cond / 1e5, "h_kJkg": h3 / 1000, "s_kJkgK": s3 / 1000, "x": 0.0},
        4: {"T_C": T4K - 273.15, "P_bar": p_evap / 1e5, "h_kJkg": h4 / 1000, "s_kJkgK": s4 / 1000, "x": float(x4) if np.isfinite(x4) else np.nan},
    }
    perf = {"COP": float(COP) if np.isfinite(COP) else np.nan,
            "Qin_kJkg": float(q_in / 1000), "Win_kJkg": float(w_in / 1000), "Qout_kJkg": float(q_out / 1000)}
    return states, perf

# Build saturation dome safely
def build_saturation_dome(ref, TevapK, TcondK):
    Tcrit = PropsSI("Tcrit", ref)
    Ttrip = PropsSI("Ttriple", ref)
    Tmin = max(Ttrip + 0.5, min(TevapK, TcondK) - 25)
    Tmax = min(Tcrit - 0.5, max(TevapK, TcondK) + 25)
    T_vals = np.linspace(Tmin, Tmax, 240)
    sL, sV, T_C = [], [], []
    for T in T_vals:
        try:
            s_liq = PropsSI("S", "T", T, "Q", 0, ref) / 1000.0
            s_vap = PropsSI("S", "T", T, "Q", 1, ref) / 1000.0
            sL.append(s_liq); sV.append(s_vap); T_C.append(T - 273.15)
        except Exception:
            continue
    return np.array(sL), np.array(sV), np.array(T_C)

# ---------------- Compute cycle & dome ----------------
try:
    states, perf = compute_cycle(refrigerant, Tevap_K, Tcond_K, superheat_K, subcool_K, eta_isentropic)
    sL, sV, T_dome_C = build_saturation_dome(refrigerant, Tevap_K, Tcond_K)
except Exception as e:
    st.error(f"Thermodynamic calculation failed: {e}")
    st.stop()

# ---------------- Layout: plot + info ----------------
plot_col, info_col = st.columns([7, 5], gap="large")

with plot_col:
    fig = go.Figure()

    # Saturation dome traces (if available)
    if len(sL) > 4 and len(sV) > 4:
        fig.add_trace(go.Scatter(x=sL, y=T_dome_C, mode='lines', name='Saturated Liquid', line=dict(color='#8aa6c1', width=2)))
        fig.add_trace(go.Scatter(x=sV, y=T_dome_C, mode='lines', name='Saturated Vapor', line=dict(color='#5a9bd8', width=2)))

    # Cycle polyline 1-2-3-4-1
    s_cycle = [states[i]["s_kJkgK"] for i in [1,2,3,4,1]]
    T_cycle = [states[i]["T_C"] for i in [1,2,3,4,1]]
    labels = ["1","2","3","4","1"]
    fig.add_trace(go.Scatter(x=s_cycle, y=T_cycle, mode='lines+markers+text',
                             line=dict(width=3, color='#ff6b6b'),
                             marker=dict(size=9, color='#c62828'),
                             text=labels, textposition="top center",
                             hovertemplate='State %{text}<br>s: %{x:.3f} kJ/kg·K<br>T: %{y:.2f} °C<extra></extra>',
                             name='Cycle'))

    fig.update_layout(template="plotly_white",
                      title=f"T–s Diagram — {refrigerant}",
                      xaxis_title="Entropy s (kJ/kg·K)",
                      yaxis_title="Temperature T (°C)",
                      height=560,
                      margin=dict(l=10, r=10, t=40, b=10))
    st.markdown("<div class='app-card'>", unsafe_allow_html=True)
    st.plotly_chart(fig, use_container_width=True, config={"displaylogo": False})
    st.markdown("</div>", unsafe_allow_html=True)

with info_col:
    # Metrics
    st.markdown("<div class='metric-card'>", unsafe_allow_html=True)
    st.markdown(f"### COP: {perf['COP']:.3f}" if np.isfinite(perf['COP']) else "### COP: —")
    st.markdown(f"**Refrigeration effect (q_in):** {perf['Qin_kJkg']:.2f} kJ/kg")
    st.markdown(f"**Compressor work (w_in):** {perf['Win_kJkg']:.2f} kJ/kg")
    st.markdown(f"**Heat rejected (q_out):** {perf['Qout_kJkg']:.2f} kJ/kg")
    st.markdown("</div>", unsafe_allow_html=True)

    # State table
    df_states = pd.DataFrame([
        {"State": i,
         "T (°C)": round(states[i]["T_C"], 3),
         "P (bar)": round(states[i]["P_bar"], 5),
         "h (kJ/kg)": round(states[i]["h_kJkg"], 3),
         "s (kJ/kg·K)": round(states[i]["s_kJkgK"], 4),
         "x (quality)": (round(states[i]["x"],3) if not np.isnan(states[i]["x"]) else "—")
         }
        for i in [1,2,3,4]
    ])
    st.dataframe(df_states, use_container_width=True)

    # Downloads
    csv_buf = io.StringIO(); df_states.to_csv(csv_buf, index=False)
    st.download_button("Download State Table (CSV)", csv_buf.getvalue(), "cycle_states.csv", "text/csv")
    settings = {"Refrigerant": refrigerant, "Tevap_C": Tevap_C, "Tcond_C": Tcond_C,
                "Superheat_K": superheat_K, "Subcool_K": subcool_K, "Eta_isentropic": eta_isentropic}
    st.download_button("Download Settings (JSON)", json.dumps(settings, indent=2), json.dumps(settings), "application/json")

# ---------------- Mind-map style flow (Plotly) ----------------
st.markdown("###  Cycle Mind Map")
mm = go.Figure()
nodes = {
    "Evaporator\n(State 1)": (0, 0),
    "Compressor\n(State 2)": (1.5, 0.9),
    "Condenser\n(State 3)": (3.0, 0),
    "Expansion Valve\n(State 4)": (1.5, -0.9),
}
mm.add_trace(go.Scatter(
    x=[v[0] for v in nodes.values()],
    y=[v[1] for v in nodes.values()],
    mode="markers+text",
    marker=dict(size=42, color=["#e8f6ff","#fff2e6","#e8fff2","#fff0f2"], line=dict(color="#dfeef7")),
    text=list(nodes.keys()), textposition="middle center", hoverinfo="skip"
))
def add_arrow(fig, a, b):
    fig.add_annotation(dict(ax=a[0], ay=a[1], x=b[0], y=b[1], axref="x", ayref="y", xref="x", yref="y",
                            showarrow=True, arrowhead=3, arrowsize=1.2, arrowwidth=2, arrowcolor="#9fb8d9"))
add_arrow(mm, nodes["Evaporator\n(State 1)"], nodes["Compressor\n(State 2)"])
add_arrow(mm, nodes["Compressor\n(State 2)"], nodes["Condenser\n(State 3)"])
add_arrow(mm, nodes["Condenser\n(State 3)"], nodes["Expansion Valve\n(State 4)"])
add_arrow(mm, nodes["Expansion Valve\n(State 4)"], nodes["Evaporator\n(State 1)"])
mm.update_xaxes(visible=False); mm.update_yaxes(visible=False)
mm.update_layout(template="plotly_white", height=260, margin=dict(l=10,r=10,t=10,b=10))
st.plotly_chart(mm, use_container_width=True, config={"displaylogo": False})

# ---------------- Graph explanation ----------------
with st.expander(" Explanation"):
    st.write("""
    - **Saturation dome**: left = saturated liquid, right = saturated vapor. Inside dome = two-phase mixture.
    - **State 1 → 2 (Compression)**: Vapor compressed to higher pressure; temperature & enthalpy rise.
    - **State 2 → 3 (Condensation)**: Heat rejected at constant (high) pressure until liquid (subcooled if subcooling > 0).
    - **State 3 → 4 (Expansion)**: Throttling/expansion — nearly isenthalpic; pressure drops, two-phase may form.
    - **State 4 → 1 (Evaporation)**: Liquid absorbs heat and evaporates at low pressure — refrigeration effect.
    - **COP** = (h1 − h4) / (h2 − h1). Higher COP → more efficient refrigeration per unit work.
    """)

# ---------------- Feature highlights ----------------
with st.expander(" Feature "):
    st.markdown("""
    1. **Real refrigerant properties** via CoolProp (R134a, R410A, R22, R32, Ammonia).  
    2. **Interactive T–s diagram** with hover labels and state markers.  
    3. **Cycle variation controls**: superheat, subcooling, compressor isentropic efficiency.  
    4. **Performance metrics & state table** with CSV/JSON export.  
    5. **Mind-map flow** for educational clarity — no external graphviz dependency.
    """)

# ---------------- Footer ----------------
st.markdown(f"<div class='footer'>Made by Bilal Waseem</div>", unsafe_allow_html=True)
