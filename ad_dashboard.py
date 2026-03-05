import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import anthropic
import re
from datetime import datetime, timedelta

# ── PAGE CONFIG ──────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Ad Performance Dashboard",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ── CUSTOM CSS ───────────────────────────────────────────────────────────────
st.markdown("""
<style>
    .main { background-color: #0f1117; }
    .metric-card {
        background: linear-gradient(135deg, #1e2130, #262b3d);
        border-radius: 12px;
        padding: 20px;
        border: 1px solid #2d3250;
        margin-bottom: 10px;
    }
    .metric-value { font-size: 2rem; font-weight: 700; color: #ffffff; }
    .metric-label { font-size: 0.85rem; color: #8892b0; text-transform: uppercase; letter-spacing: 1px; }
    .metric-delta-pos { color: #4ade80; font-size: 0.9rem; }
    .metric-delta-neg { color: #f87171; font-size: 0.9rem; }
    .section-header {
        font-size: 1.2rem; font-weight: 600; color: #ccd6f6;
        border-left: 3px solid #5865f2; padding-left: 10px;
        margin: 20px 0 10px 0;
    }
    .ai-box {
        background: linear-gradient(135deg, #1a1f35, #1e2540);
        border: 1px solid #5865f2;
        border-radius: 12px;
        padding: 20px;
        color: #ccd6f6;
        line-height: 1.7;
    }
    .stChatMessage { background: #1e2130 !important; border-radius: 10px !important; }
</style>
""", unsafe_allow_html=True)

# ── SIDEBAR ──────────────────────────────────────────────────────────────────
with st.sidebar:
    st.markdown("## ⚙️ Configuration")

    sheet_url = st.text_input(
        "Google Sheet URL",
        placeholder="Paste your public Google Sheet link here",
        help="Make sure your sheet is set to 'Anyone with the link can view'"
    )

    anthropic_key = st.text_input(
        "Anthropic API Key",
        type="password",
        placeholder="sk-ant-...",
        help="Get your key at console.anthropic.com"
    )

    st.markdown("---")
    st.markdown("### 📅 Date Filter")
    date_range = st.selectbox("Show data for", ["Last 7 days", "Last 14 days", "Last 30 days", "Last 90 days", "All time"])

    st.markdown("---")
    st.markdown("### 📌 About")
    st.markdown("This dashboard pulls live data from your Google Sheet and uses Claude AI to generate insights.")

# ── HELPERS ──────────────────────────────────────────────────────────────────
def sheet_url_to_csv(url: str) -> str:
    """Convert any Google Sheets URL to a CSV export URL."""
    # Extract spreadsheet ID
    match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", url)
    if not match:
        return None
    sheet_id = match.group(1)
    # Extract gid if present
    gid_match = re.search(r"gid=(\d+)", url)
    gid = gid_match.group(1) if gid_match else "0"
    return f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=csv&gid={gid}"

@st.cache_data(ttl=300)  # Cache for 5 minutes
def load_sheet(url: str) -> pd.DataFrame:
    csv_url = sheet_url_to_csv(url)
    if not csv_url:
        return None
    df = pd.read_csv(csv_url)
    return df

def detect_date_col(df: pd.DataFrame) -> str:
    for col in df.columns:
        if any(kw in col.lower() for kw in ["date", "day", "time", "week", "month"]):
            return col
    return None

def detect_numeric_cols(df: pd.DataFrame) -> list:
    return df.select_dtypes(include=["number"]).columns.tolist()

def filter_by_date(df: pd.DataFrame, date_col: str, range_str: str) -> pd.DataFrame:
    if date_col is None or range_str == "All time":
        return df
    try:
        df[date_col] = pd.to_datetime(df[date_col])
        days_map = {"Last 7 days": 7, "Last 14 days": 14, "Last 30 days": 30, "Last 90 days": 90}
        days = days_map.get(range_str, 30)
        cutoff = datetime.now() - timedelta(days=days)
        return df[df[date_col] >= cutoff]
    except Exception:
        return df

def format_number(n):
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    elif n >= 1_000:
        return f"{n/1_000:.1f}K"
    return f"{n:,.2f}"

def get_ai_response(prompt: str, api_key: str) -> str:
    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=1024,
        messages=[{"role": "user", "content": prompt}]
    )
    return message.content[0].text

# ── MAIN APP ─────────────────────────────────────────────────────────────────
st.markdown("# 📊 Ad Performance Dashboard")
st.markdown("Live data from Google Sheets · Powered by Claude AI")
st.markdown("---")

if not sheet_url:
    st.info("👈 Paste your **Google Sheet URL** in the sidebar to get started.")
    st.markdown("""
    **How to share your Google Sheet:**
    1. Open your Google Sheet
    2. Click **Share** → **Change to anyone with the link**
    3. Set permission to **Viewer**
    4. Copy the link and paste it in the sidebar
    """)
    st.stop()

# Load data
with st.spinner("Loading your ad data..."):
    df = load_sheet(sheet_url)

if df is None or df.empty:
    st.error("❌ Could not load the sheet. Make sure the URL is correct and the sheet is publicly accessible.")
    st.stop()

# Detect columns
date_col = detect_date_col(df)
numeric_cols = detect_numeric_cols(df)

# Filter by date
df_filtered = filter_by_date(df, date_col, date_range)

# ── KPI METRICS ──────────────────────────────────────────────────────────────
st.markdown('<div class="section-header">📈 Key Metrics</div>', unsafe_allow_html=True)

# Auto-detect important ad columns
col_keywords = {
    "spend":       ["spend", "cost", "budget", "amount"],
    "impressions": ["impression", "impr", "reach"],
    "clicks":      ["click"],
    "ctr":         ["ctr", "click.through", "click through"],
    "conversions": ["conversion", "convert", "result"],
    "cpc":         ["cpc", "cost.per.click", "cost per click"],
    "cpm":         ["cpm", "cost.per.mille", "cost per mille"],
    "roas":        ["roas", "return on ad"],
}

detected = {}
for key, keywords in col_keywords.items():
    for col in numeric_cols:
        if any(kw in col.lower() for kw in keywords):
            detected[key] = col
            break

metric_cols = st.columns(min(len(detected), 4)) if detected else st.columns(4)

for i, (key, col) in enumerate(list(detected.items())[:8]):
    val = df_filtered[col].sum() if key not in ["ctr", "cpc", "cpm", "roas"] else df_filtered[col].mean()
    col_idx = i % 4
    with metric_cols[col_idx]:
        prefix = "$" if key in ["spend", "cpc", "cpm"] else ""
        suffix = "%" if key == "ctr" else ("x" if key == "roas" else "")
        st.metric(
            label=col,
            value=f"{prefix}{format_number(val)}{suffix}"
        )

if not detected:
    # Fallback: show first 4 numeric cols
    cols_to_show = numeric_cols[:4]
    metric_cols = st.columns(len(cols_to_show))
    for i, col in enumerate(cols_to_show):
        with metric_cols[i]:
            st.metric(label=col, value=format_number(df_filtered[col].sum()))

st.markdown("---")

# ── CHARTS ───────────────────────────────────────────────────────────────────
st.markdown('<div class="section-header">📉 Trends Over Time</div>', unsafe_allow_html=True)

if date_col and len(numeric_cols) > 0:
    chart_col1, chart_col2 = st.columns(2)

    # Chart 1: Spend or first metric over time
    spend_col = detected.get("spend", numeric_cols[0])
    with chart_col1:
        try:
            fig = px.area(
                df_filtered.sort_values(date_col),
                x=date_col, y=spend_col,
                title=f"{spend_col} Over Time",
                color_discrete_sequence=["#5865f2"],
                template="plotly_dark"
            )
            fig.update_layout(paper_bgcolor="#1e2130", plot_bgcolor="#1e2130", margin=dict(t=40, b=20))
            st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.warning(f"Could not render chart: {e}")

    # Chart 2: CTR or clicks over time
    ctr_col = detected.get("ctr", detected.get("clicks", numeric_cols[min(1, len(numeric_cols)-1)]))
    with chart_col2:
        try:
            fig2 = px.line(
                df_filtered.sort_values(date_col),
                x=date_col, y=ctr_col,
                title=f"{ctr_col} Over Time",
                color_discrete_sequence=["#4ade80"],
                template="plotly_dark"
            )
            fig2.update_layout(paper_bgcolor="#1e2130", plot_bgcolor="#1e2130", margin=dict(t=40, b=20))
            st.plotly_chart(fig2, use_container_width=True)
        except Exception as e:
            st.warning(f"Could not render chart: {e}")

    # Chart 3: Compare multiple metrics (if enough cols)
    if len(numeric_cols) >= 3:
        st.markdown("#### Multi-Metric Comparison")
        selected_metrics = st.multiselect(
            "Select metrics to compare",
            options=numeric_cols,
            default=numeric_cols[:3]
        )
        if selected_metrics:
            try:
                fig3 = px.bar(
                    df_filtered.sort_values(date_col),
                    x=date_col, y=selected_metrics,
                    barmode="group",
                    title="Metric Comparison",
                    template="plotly_dark",
                    color_discrete_sequence=px.colors.qualitative.Vivid
                )
                fig3.update_layout(paper_bgcolor="#1e2130", plot_bgcolor="#1e2130", margin=dict(t=40, b=20))
                st.plotly_chart(fig3, use_container_width=True)
            except Exception as e:
                st.warning(f"Could not render comparison chart: {e}")
else:
    st.info("No date column detected. Showing distribution charts instead.")
    if numeric_cols:
        col_to_plot = st.selectbox("Select metric", numeric_cols)
        fig = px.histogram(df_filtered, x=col_to_plot, template="plotly_dark", color_discrete_sequence=["#5865f2"])
        fig.update_layout(paper_bgcolor="#1e2130", plot_bgcolor="#1e2130")
        st.plotly_chart(fig, use_container_width=True)

st.markdown("---")

# ── RAW DATA TABLE ────────────────────────────────────────────────────────────
with st.expander("🗂️ View Raw Data"):
    st.dataframe(df_filtered, use_container_width=True, height=300)
    st.caption(f"Showing {len(df_filtered):,} rows · Last refreshed: {datetime.now().strftime('%H:%M:%S')}")
    if st.button("🔄 Refresh Data"):
        st.cache_data.clear()
        st.rerun()

st.markdown("---")

# ── AI SECTION ────────────────────────────────────────────────────────────────
st.markdown('<div class="section-header">🤖 AI-Powered Analysis</div>', unsafe_allow_html=True)

if not anthropic_key:
    st.warning("⚠️ Enter your **Anthropic API Key** in the sidebar to enable AI features.")
else:
    # Prepare data summary for AI context
    data_summary = df_filtered.describe().round(2).to_string()
    recent_data = df_filtered.tail(10).to_string(index=False) if len(df_filtered) > 0 else "No data"
    columns_info = ", ".join(df_filtered.columns.tolist())

    ai_context = f"""
You are an expert digital advertising analyst. Here is the ad performance data:

COLUMNS: {columns_info}
DATE RANGE: {date_range}
TOTAL ROWS: {len(df_filtered)}

STATISTICS SUMMARY:
{data_summary}

MOST RECENT DATA (last 10 rows):
{recent_data}
"""

    tab1, tab2, tab3 = st.tabs(["💡 Auto Insights", "💬 Ask the Data", "📄 Generate Report"])

    # TAB 1: Auto Insights
    with tab1:
        if st.button("✨ Generate Insights", type="primary"):
            with st.spinner("Claude is analyzing your ad data..."):
                prompt = ai_context + """
Please analyze this ad performance data and provide:
1. **Top 3 Key Findings** - most important observations
2. **What's Working** - best performing areas
3. **Red Flags** - metrics that need attention
4. **Recommendations** - 3 concrete action items

Keep it concise, specific to the numbers, and actionable.
"""
                try:
                    response = get_ai_response(prompt, anthropic_key)
                    st.markdown('<div class="ai-box">', unsafe_allow_html=True)
                    st.markdown(response)
                    st.markdown('</div>', unsafe_allow_html=True)
                except Exception as e:
                    st.error(f"AI error: {e}")

    # TAB 2: Ask the Data
    with tab2:
        st.markdown("Ask any question about your ad performance data.")

        if "chat_history" not in st.session_state:
            st.session_state.chat_history = []

        for msg in st.session_state.chat_history:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        if user_q := st.chat_input("e.g. Which day had the highest CTR? What was my average CPC last week?"):
            st.session_state.chat_history.append({"role": "user", "content": user_q})
            with st.chat_message("user"):
                st.markdown(user_q)

            with st.chat_message("assistant"):
                with st.spinner("Analyzing..."):
                    prompt = ai_context + f"\n\nUser question: {user_q}\n\nAnswer based strictly on the data provided. Be specific with numbers."
                    try:
                        answer = get_ai_response(prompt, anthropic_key)
                        st.markdown(answer)
                        st.session_state.chat_history.append({"role": "assistant", "content": answer})
                    except Exception as e:
                        st.error(f"AI error: {e}")

    # TAB 3: Generate Report
    with tab3:
        report_type = st.selectbox("Report type", ["Weekly Performance Summary", "Monthly Review", "Campaign Analysis", "Executive Summary"])
        include_recs = st.checkbox("Include recommendations", value=True)

        if st.button("📄 Generate Report", type="primary"):
            with st.spinner("Writing your report..."):
                prompt = ai_context + f"""
Write a professional {report_type} for this ad campaign data.

Structure:
- Executive Summary (2-3 sentences)
- Performance Highlights
- Key Metrics Breakdown
- Trends Observed
{"- Strategic Recommendations" if include_recs else ""}
- Conclusion

Use a professional tone suitable for a business report. Reference specific numbers from the data.
"""
                try:
                    report = get_ai_response(prompt, anthropic_key)
                    st.markdown('<div class="ai-box">', unsafe_allow_html=True)
                    st.markdown(f"## {report_type}")
                    st.markdown(f"*Generated: {datetime.now().strftime('%B %d, %Y at %H:%M')}*")
                    st.markdown("---")
                    st.markdown(report)
                    st.markdown('</div>', unsafe_allow_html=True)
                    st.download_button(
                        "⬇️ Download Report (.txt)",
                        data=report,
                        file_name=f"ad_report_{datetime.now().strftime('%Y%m%d')}.txt",
                        mime="text/plain"
                    )
                except Exception as e:
                    st.error(f"AI error: {e}")

# ── FOOTER ────────────────────────────────────────────────────────────────────
st.markdown("---")
st.markdown(
    "<center><small style='color:#555'>Ad Performance Dashboard · Data refreshes every 5 minutes · Built with Streamlit + Claude AI</small></center>",
    unsafe_allow_html=True
)
