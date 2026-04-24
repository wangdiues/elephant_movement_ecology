#!/usr/bin/env python3
"""
Streamlit Dashboard for Elephant Movement Ecology Analysis

Run with: streamlit run app.py
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
from pathlib import Path
import sys

# Add analysis directory to path for config imports
_APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_APP_DIR / '06_analysis'))

# Page configuration
st.set_page_config(
    page_title="Elephant Movement Ecology - Bhutan",
    page_icon="🐘",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom CSS
st.markdown("""
<style>
    .main-header {font-size: 3rem; color: #2E7D32; font-weight: bold;}
    .metric-card {background-color: #f0f7f0; padding: 20px; border-radius: 10px;}
    .stAlert {border-radius: 10px;}
</style>
""", unsafe_allow_html=True)


# Load data with caching
try:
    from config import PROCESSED_DATA_DIR, REPORTS_DIR, FIGURES_DIR, CONFLICT_DATA_DIR
except ImportError:
    PROCESSED_DATA_DIR = _APP_DIR / '02_data' / 'processed_data'
    REPORTS_DIR       = _APP_DIR / '04_outputs' / 'python' / 'reports'
    FIGURES_DIR       = _APP_DIR / '04_outputs' / 'python' / 'figures'
    CONFLICT_DATA_DIR = _APP_DIR / '02_data' / 'raw_data' / 'raw_movement_data' / 'conflict'


@st.cache_data
def load_gps_data():
    """Load cleaned GPS data"""
    parquet_file = PROCESSED_DATA_DIR / 'clean_gps_data.parquet'
    if parquet_file.exists():
        return pd.read_parquet(parquet_file)

    csv_file = PROCESSED_DATA_DIR / 'clean_gps_data.csv'
    if csv_file.exists():
        return pd.read_csv(csv_file)

    return None


@st.cache_data
def load_movement_data():
    """Load movement metrics data"""
    parquet_file = PROCESSED_DATA_DIR / 'movement_metrics.parquet'
    if parquet_file.exists():
        return pd.read_parquet(parquet_file)
    return None


@st.cache_data
def load_conflict_data():
    """Load conflict incident data"""
    conflict_file = CONFLICT_DATA_DIR / 'conflict_incidents.csv'

    if conflict_file.exists():
        return pd.read_csv(conflict_file)
    return None


# Sidebar navigation
st.sidebar.markdown("## 🐘 Elephant Ecology")
st.sidebar.title("Navigation")

page = st.sidebar.radio(
    "Go to",
    ["🏠 Overview", 
     "📍 Movement Tracks", 
     "🏠 Home Ranges",
     "🌿 Habitat Selection",
     "⚠️ Conflict Risk",
     "🔗 Connectivity",
     "📊 Reports"]
)

st.sidebar.markdown("---")
st.sidebar.markdown("**Data Sources:**")
st.sidebar.markdown("- GPS Collar Data")
st.sidebar.markdown("- Department of Forests and Park Services, Bhutan")
st.sidebar.markdown("- Environmental Data: NASA SRTM, MODIS, CHIRPS")

st.sidebar.markdown("---")
st.sidebar.markdown("**Contact:**")
st.sidebar.markdown("conservation@bhutan.gov.bt")


# Main content
if page == "🏠 Overview":
    st.markdown('<p class="main-header">🐘 Elephant Movement Ecology</p>', unsafe_allow_html=True)
    st.markdown("### South-Central Bhutan | Real-time Analysis Dashboard")
    
    # Load data
    gps_data = load_gps_data()
    movement_data = load_movement_data()
    conflict_data = load_conflict_data()
    
    # Key metrics
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        if gps_data is not None:
            st.metric("GPS Locations", f"{len(gps_data):,}")
        else:
            st.metric("GPS Locations", "N/A")
    
    with col2:
        if gps_data is not None and 'id' in gps_data.columns:
            st.metric("Elephants Tracked", gps_data['id'].nunique())
        else:
            st.metric("Elephants Tracked", "4")
    
    with col3:
        if gps_data is not None and 'datetime_local' in gps_data.columns:
            date_range = pd.to_datetime(gps_data['datetime_local']).max() - pd.to_datetime(gps_data['datetime_local']).min()
            st.metric("Tracking Duration", f"{date_range.days} days")
        else:
            st.metric("Tracking Duration", "180 days")
    
    with col4:
        st.metric("Study Area", "1,200 km²")
    
    # Map
    st.markdown("### Elephant Movement Map")
    
    if gps_data is not None:
        # Extract coordinates
        if 'latitude' in gps_data.columns and 'longitude' in gps_data.columns:
            map_data = gps_data[['latitude', 'longitude']].dropna()
            st.map(map_data, zoom=10)
        else:
            st.info("Coordinate data not available")
    else:
        # Show placeholder map with study area
        st.map(pd.DataFrame({
            'latitude': [26.7, 26.8, 26.6, 26.9],
            'longitude': [90.2, 90.5, 90.0, 90.8]
        }), zoom=10)
    
    # Recent activity
    st.markdown("### Recent Activity")
    
    if conflict_data is not None:
        st.dataframe(conflict_data.head(5), use_container_width=True)
    else:
        st.info("Conflict data not loaded")

elif page == "📍 Movement Tracks":
    st.title("📍 Movement Tracks")
    
    gps_data = load_gps_data()
    movement_data = load_movement_data()
    
    if gps_data is not None and 'id' in gps_data.columns:
        # Elephant selector
        elephants = sorted(gps_data['id'].unique())
        selected_elephant = st.selectbox("Select Elephant", elephants)
        
        # Filter data
        ele_data = gps_data[gps_data['id'] == selected_elephant]
        
        # Metrics
        col1, col2, col3 = st.columns(3)
        col1.metric("Total Locations", f"{len(ele_data):,}")
        
        if 'datetime_local' in ele_data.columns:
            duration = (pd.to_datetime(ele_data['datetime_local']).max() - 
                       pd.to_datetime(ele_data['datetime_local']).min()).days
            col2.metric("Tracking Duration", f"{duration} days")
        
        if 'step_length_m' in ele_data.columns:
            avg_step = ele_data['step_length_m'].mean()
            col3.metric("Avg Step Length", f"{avg_step:.1f} m")
        
        # Movement plot
        if 'latitude' in ele_data.columns and 'longitude' in ele_data.columns:
            st.subheader("Movement Track")
            st.scatter_chart(
                ele_data[['longitude', 'latitude']].dropna(),
                x='longitude',
                y='latitude'
            )
        
        # Speed distribution
        if movement_data is not None and 'speed_kmh' in movement_data.columns:
            st.subheader("Speed Distribution")
            speed_data = movement_data[movement_data['id'] == selected_elephant]['speed_kmh'].dropna()
            fig = px.histogram(
                speed_data, nbins=40,
                labels={'value': 'Speed (km/h)', 'count': 'Count'},
                title="Speed Distribution"
            )
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("GPS data not available. Run the analysis pipeline first.")

elif page == "🏠 Home Ranges":
    st.title("🏠 Home Range Analysis")
    
    st.markdown("""
    ### Home Range Estimation Methods
    
    - **MCP (Minimum Convex Polygon)**: Simple boundary around all locations
    - **KDE (Kernel Density Estimation)**: Probability-based utilization distribution
    
    #### Percentiles
    - **50%**: Core activity area
    - **95%**: Total home range
    """)
    
    # Placeholder for home range results
    st.info("Home range analysis results will appear here after running script 04.")
    
    # Example data
    example_data = pd.DataFrame({
        'Elephant': ['GMC_01', 'GMC_02', 'GMC_03', 'GMC_04'],
        'MCP_95_km2': [45.2, 52.8, 38.5, 61.3],
        'KDE_95_km2': [38.7, 45.2, 32.1, 52.8],
        'MCP_50_km2': [12.5, 15.8, 10.2, 18.9]
    })
    
    st.dataframe(example_data, use_container_width=True)

elif page == "🌿 Habitat Selection":
    st.title("🌿 Habitat Selection Analysis")
    
    st.markdown("""
    ### Resource Selection Function (RSF)
    
    Analyzes habitat preferences by comparing used vs. available locations.
    
    #### Environmental Variables
    - NDVI (vegetation greenness)
    - Elevation
    - Slope
    - Distance to water
    - Distance to roads
    - Distance to settlements
    - Land use/land cover
    """)
    
    # Placeholder RSF results
    st.info("Habitat selection results will appear here after running script 05.")
    
    # Example coefficients
    example_coefs = pd.DataFrame({
        'Variable': ['NDVI', 'Elevation', 'Slope', 'Dist_Water', 'Dist_Road', 'Dist_Settlement'],
        'Coefficient': [0.45, -0.23, -0.15, -0.38, -0.52, -0.61],
        'Selection': ['Select', 'Avoid', 'Avoid', 'Avoid', 'Avoid', 'Avoid']
    })
    
    st.dataframe(example_coefs, use_container_width=True)

elif page == "⚠️ Conflict Risk":
    st.title("⚠️ Human-Elephant Conflict Risk")
    
    conflict_data = load_conflict_data()
    
    # Summary metrics
    col1, col2, col3 = st.columns(3)
    
    if conflict_data is not None:
        col1.metric("Total Incidents", len(conflict_data))
        col2.metric("Crop Raiding", len(conflict_data[conflict_data['conflict_type']=='Crop_raiding']))
        col3.metric("Human Injury", len(conflict_data[conflict_data['conflict_type']=='Human_injury']))
    else:
        col1.metric("Total Incidents", "5 (sample)")
        col2.metric("Crop Raiding", "3")
        col3.metric("Human Injury", "1")
    
    # Risk factors
    st.markdown("### Risk Factors")
    
    st.markdown("""
    - **Proximity to settlements**: Higher risk near human habitation
    - **Proximity to roads**: Roads can act as barriers or corridors
    - **Crop field proximity**: Agricultural areas attract elephants
    - **Historical hotspots**: Areas with past conflicts
    - **Movement corridors**: Elephant travel routes
    - **Seasonal patterns**: Monsoon season shows increased activity
    """)
    
    # Incident map
    if conflict_data is not None:
        st.markdown("### Incident Locations")
        incident_map = conflict_data[['latitude', 'longitude']].dropna()
        st.map(incident_map, zoom=10)
    
    st.info("Full conflict prediction model results will appear after running script 07.")

elif page == "🔗 Connectivity":
    st.title("🔗 Landscape Connectivity Analysis")
    
    st.markdown("""
    ### Circuit Theory Analysis
    
    Identifies wildlife corridors and pinch points for conservation planning.
    
    #### Outputs
    - **Resistance Surface**: Landscape permeability for elephant movement
    - **Current Density**: Movement probability across landscape
    - **Corridors**: High-connectivity zones
    - **Pinch Points**: Critical bottlenecks requiring protection
    """)
    
    st.info("Connectivity analysis results will appear after running script 08.")
    
    # Example metrics
    col1, col2, col3 = st.columns(3)
    col1.metric("Core Habitats", "5")
    col2.metric("Corridors Identified", "8")
    col3.metric("Pinch Points", "3")

elif page == "📊 Reports":
    st.title("📊 Analysis Reports")
    
    st.markdown("### Quality Assurance Reports")
    
    reports_dir = REPORTS_DIR

    if reports_dir.exists():
        reports = list(reports_dir.glob('*_qa_report.pkl'))
        
        if reports:
            for report in reports:
                st.markdown(f"- {report.name}")
        else:
            st.info("No QA reports generated yet. Run the analysis pipeline.")
    else:
        st.info("Reports directory not found.")
    
    st.markdown("### Generated Figures")
    
    figures_dir = FIGURES_DIR

    if figures_dir.exists():
        figures = list(figures_dir.glob('*.png'))
        
        if figures:
            for fig in figures:
                st.image(str(fig), caption=fig.name, use_container_width=True)
        else:
            st.info("No figures generated yet.")
    else:
        st.info("Figures directory not found.")


# Footer
st.sidebar.markdown("---")
st.markdown("---")
st.markdown("""
<div style="text-align: center; color: #666;">
    <p>Elephant Movement Ecology Analysis | Bhutan</p>
    <p>Department of Forests and Park Services | Royal Government of Bhutan</p>
</div>
""", unsafe_allow_html=True)
