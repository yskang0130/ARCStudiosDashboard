import os
import uuid
import io
import base64
import pandas as pd
import dash
from dash import dcc, html, Input, Output, State
import plotly.express as px
from sqlalchemy import create_engine, text
from datetime import datetime

from etl import run_etl
from dotenv import load_dotenv
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
engine = create_engine(DATABASE_URL)

app = dash.Dash(__name__)
app.title = "ARC Dashboard"
server = app.server


# Define event group mapping
def map_event_group(event_id):
    if event_id in [1,2,3]:
        return 'Camp2024-London'
    elif event_id in [4,5,6]:
        return 'Camp2024-Seoul'
    elif event_id in [7,8,9]:
        return 'Camp2025-London'
    elif event_id in [10,11,12]:
        return 'Camp2025-Seoul'
    return 'other'

app.layout = html.Div([
    html.H2("ARC Event Data Uploader & Dashboard"),
    dcc.Upload(
        id='upload-data',
        children=html.Button("Upload Excel File"),
        multiple=False
    ),
    html.Div(id='upload-status'),
    html.Br(),
    html.Div([
        html.Label("Or Enter Session ID to Recall:"),
        dcc.Input(id='session-id-input', type='text'),
        html.Button("Load Dashboard", id='load-button'),
        html.Div(id='session-status')
    ]),
    html.Hr(),
    html.Div(id='dashboard-container'),
    dcc.Store(id='engagement-store')
])

def cleanup_sessions():
    with engine.begin() as conn:
        for table in [
            'fact_event_engagement',
            'fact_sales_events',
            'fact_sales_monthly',
            'fact_shopping_cart'
        ]:
            conn.execute(text(f"""
                DELETE FROM {table}
                WHERE uploaded_at < NOW() - INTERVAL '60 minutes'
            """))

@app.callback(
    Output('upload-status', 'children'),
    Input('upload-data', 'contents'),
    State('upload-data', 'filename')
)
def handle_upload(contents, filename):
    if contents is None:
        return ""
    try:
        content_type, content_string = contents.split(',')
        decoded = io.BytesIO(base64.b64decode(content_string))
        session_id = str(uuid.uuid4())[:8]
        dataframes = run_etl(decoded)

        with engine.begin() as conn:
            for table_name, df in dataframes.items():
                df['session_id'] = session_id
                df['uploaded_at'] = datetime.now()
                df.to_sql(table_name, conn, if_exists='append', index=False)
        return html.Div([
            html.P(f"Upload successful. Session ID: {session_id}"),
            html.P("Use this ID to revisit the dashboard within 60 minutes.")
        ])
    except Exception as e:
        return f"Error during upload: {str(e)}"

def build_dashboard(session_id, conn):
    df_event_metrics = pd.read_sql(f"SELECT * FROM event_metrics WHERE session_id = '{session_id}'", conn)
    df_monthly_metrics = pd.read_sql(f"SELECT * FROM monthly_metrics WHERE session_id = '{session_id}'", conn)
    df_engagement = pd.read_sql(f"SELECT * FROM fact_event_engagement WHERE session_id = '{session_id}'", conn)
    df_sales = pd.read_sql(f"SELECT * FROM fact_sales_events WHERE session_id = '{session_id}'", conn)
    df_cart = pd.read_sql(f"SELECT * FROM fact_shopping_cart WHERE session_id = '{session_id}'", conn)
    df_event = pd.read_sql(f"SELECT * FROM dim_event WHERE session_id = '{session_id}'", conn)
    df_promo = pd.read_sql(f"SELECT * FROM dim_promo WHERE session_id = '{session_id}'", conn)

    if df_event_metrics.empty:
        return html.Div("No data found for this session.")
    # Add event groups
    df_event_metrics["EventGroup"] = df_event_metrics["EventID"].apply(map_event_group)
    df_engagement = df_engagement.merge(df_event, on="EventID", how="left")
    df_engagement["EventGroup"] = df_engagement["EventID"].apply(map_event_group)
    df_cart = df_cart.merge(df_sales[["EventID", "PromoKey"]], on="EventID", how="left")
    df_cart = df_cart.merge(df_promo, on="PromoKey", how="left")
    df_cart["EventGroup"] = df_cart["EventID"].apply(map_event_group)

    # df_engagement = df_engagement.merge(df_event, on="EventID", how="left")
    # df_cart = df_cart.merge(df_sales[["EventID", "PromoKey"]], on="EventID", how="left")
    # df_cart = df_cart.merge(df_promo, on="PromoKey", how="left")
 
    # ---------------- Overview Tab ----------------

    revenue_fig = px.bar(
        df_event_metrics.groupby("EventGroup")["EventRevenue"].sum().reset_index(),
        x="EventGroup", y="EventRevenue", title="Revenue per Event Group"
    )

    participants_fig = px.bar(
        df_engagement.groupby("EventGroup")["StudentID"].count().reset_index(name="ParticipantCount"),
        x="EventGroup", y="ParticipantCount", title="Participants per Event Group"
    )

    # pen_fig = px.bar(df_event_metrics, x="EventID", y="EventPromoPenetrationRate", title="Promo Penetration Rate per Event")
    overview_tab = html.Div([
        html.H4("Revenue Overview"),
        dcc.Graph(figure=revenue_fig),
        html.H4("Participation Overview"),
        dcc.Graph(figure=participants_fig)
    ])

    # ---------------- Participants Tab ----------------

    unique_dates = sorted(df_engagement["EventDateKey"].dropna().unique())
    if len(unique_dates) > 0:
        min_date = pd.to_datetime(str(int(min(unique_dates))), format='%Y%m%d')
        max_date = pd.to_datetime(str(int(max(unique_dates))), format='%Y%m%d')
    else:
        min_date = max_date = None

    student_count_fig = px.bar(
        df_engagement.groupby("EventGroup")["StudentID"].nunique().reset_index(name="StudentCount"),
        x="EventGroup", y="StudentCount", title="Student Count per Event Group"
    )

    participant_tab = html.Div([
        html.H4("Filter by Event Date:"),
        dcc.DatePickerRange(id='participant-date-picker', start_date=min_date, end_date=max_date, display_format='YYYY-MM-DD'),
        html.Br(),
        dcc.Graph(id='location-graph'),
        dcc.Graph(figure=student_count_fig)
    ])

    # ---------------- Promotions Tab ----------------
    
    # promo_pen_fig = px.bar(
    #     df_cart.groupby("EventGroup")["PromoKey"].apply(lambda x: x.notna().mean()).reset_index(name="PromoPenRate"),
    #     x="EventGroup", y="PromoPenRate", title="Promo Penetration Rate per Event Group"
    # )

    promo_pen_fig = px.bar(df_event_metrics, x="EventID", y="EventPromoPenetrationRate", title="Promo Penetration Rate per Event")
    
    funnel_counts = df_cart["order_converted"].value_counts().rename(index={1: "Not Converted", 0: "Converted"})
    funnel_fig = px.pie(names=funnel_counts.index, values=funnel_counts.values, title="Conversion Ratio")
    time_fig = px.box(df_cart[df_cart["category_time_bucket"] != "Not Converted"], x="DiscountType", y="conversion_time", title="Conversion Time by Discount Type")
    promo_tab = html.Div([dcc.Graph(figure=promo_pen_fig), dcc.Graph(figure=time_fig)])

    # ---------------- Monthly Trends Tab ----------------

    monthly_rev_fig = px.line(df_monthly_metrics, x="MonthYear", y="MonthlyRevenue", title="Monthly Revenue Trend")
    monthly_pen_fig = px.line(df_monthly_metrics, x="MonthYear", y="MonthlyPromoPenetrationRate", title="Monthly Promo Penetration")
    monthly_tab = html.Div([dcc.Graph(figure=monthly_rev_fig), dcc.Graph(figure=monthly_pen_fig)])

    # ---------------- Cart Conversion Tab ----------------

    conversion_box = px.box(
        df_cart[df_cart["category_time_bucket"] != "Not Converted"],
        x="category_time_bucket",
        y="conversion_time",
        title="Conversion Time by Category Bucket"
    )

    bucket_counts = df_cart["category_time_bucket"].value_counts().reset_index()
    bucket_counts.columns = ["Category", "Count"]  # Rename columns explicitly
    bucket_bar = px.bar(
        bucket_counts,
        x="Category",
        y="Count",
        title="Shopping Cart Time Bucket Distribution"
    )

    cart_conversion_tab = html.Div([
        dcc.Graph(figure=funnel_fig),
        dcc.Graph(figure=conversion_box),
        dcc.Graph(figure=bucket_bar)
    ])
   
    df_engagement["EventDate"] = pd.to_datetime(df_engagement["EventDateKey"].fillna(0).astype(int).astype(str), format='%Y%m%d', errors='coerce')

    return html.Div([
        dcc.Tabs([
            dcc.Tab(label="Overview", children=[overview_tab]),
            dcc.Tab(label="Participants", children=[participant_tab]),
            dcc.Tab(label="Promotions", children=[promo_tab]),
            dcc.Tab(label="Monthly Trends", children=[monthly_tab]),
            dcc.Tab(label="Cart Conversion", children=[cart_conversion_tab])
        ]),
        dcc.Store(id='engagement-store', data=df_engagement.to_dict("records"))
    ])

@app.callback(
    Output('dashboard-container', 'children'),
    Output('session-status', 'children'),
    Input('load-button', 'n_clicks'),
    State('session-id-input', 'value')
)
def load_dashboard(n_clicks, session_id):
    if not n_clicks or not session_id:
        return dash.no_update, ""
    try:
        with engine.begin() as conn:
            dashboard = build_dashboard(session_id, conn)
        return dashboard, f"Loaded session: {session_id}"
    except Exception as e:
        return "", f"Dashboard error: {str(e)}"

@app.callback(
    Output('location-graph', 'figure'),
    Input('participant-date-picker', 'start_date'),
    Input('participant-date-picker', 'end_date'),
    State('engagement-store', 'data')
)
def update_participant_graphs(start_date, end_date, data):
    if not data:
        return dash.no_update, dash.no_update
    df = pd.DataFrame(data)
    df["EventDate"] = pd.to_datetime(df["EventDateKey"].fillna(0).astype(int).astype(str), format='%Y%m%d', errors='coerce')
    if start_date and end_date:
        df = df[(df["EventDate"] >= pd.to_datetime(start_date)) & (df["EventDate"] <= pd.to_datetime(end_date))]
    location_fig = px.bar(df.groupby("Location").size().reset_index(name="Participants"), x="Location", y="Participants", title="Participant Count per Location")
    return location_fig

if __name__ == "__main__":
   port = int(os.environ.get("PORT", 8080))  # Render expects port 8080
   app.run(host="0.0.0.0", port=port, debug=True)

# if __name__ == "__main__":
#     app.run(debug=True)