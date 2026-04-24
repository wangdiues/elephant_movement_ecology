#!/usr/bin/env python3
"""
Test suite for GPS data cleaning module

Tests coordinate validation, speed filtering, and data quality checks.
"""

import pytest
import pandas as pd
import numpy as np
from pathlib import Path
import sys
from datetime import datetime

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from config import params, STUDY_AREA_BBOX


class TestConfig:
    """Test configuration module"""
    
    def test_study_area_valid(self):
        """Test that study area bounding box is valid"""
        assert STUDY_AREA_BBOX['xmin'] < STUDY_AREA_BBOX['xmax']
        assert STUDY_AREA_BBOX['ymin'] < STUDY_AREA_BBOX['ymax']
        # Bhutan latitude: 26-28°N
        assert 26 <= STUDY_AREA_BBOX['ymin'] <= 28
        assert 26 <= STUDY_AREA_BBOX['ymax'] <= 28
        # Bhutan longitude: 88-92°E
        assert 88 <= STUDY_AREA_BBOX['xmin'] <= 92
        assert 88 <= STUDY_AREA_BBOX['xmax'] <= 92
    
    def test_params_valid(self):
        """Test that analysis parameters are valid"""
        assert params.speed_threshold_kmh > 0
        assert params.speed_threshold_kmh <= 100  # Reasonable max
        assert params.n_behavioral_states >= 2
        assert params.n_behavioral_states <= 10  # Reasonable max
        assert params.seed == 42  # Reproducibility
        assert params.hdop_threshold > 0
        assert params.min_satellites >= 0
    
    def test_timezone_valid(self):
        """Test that timezone is valid"""
        from config import TIMEZONE_STR
        assert TIMEZONE_STR == "Asia/Thimphu"
    
    def test_paths_defined(self):
        """Test that all required paths are defined"""
        from config import (
            PROJECT_ROOT,
            RAW_DATA_DIR,
            PROCESSED_DATA_DIR,
            OUTPUTS_DIR,
        )
        assert PROJECT_ROOT.exists() or str(PROJECT_ROOT).startswith('E:')
        assert str(RAW_DATA_DIR).endswith('raw_data')
        assert str(PROCESSED_DATA_DIR).endswith('processed_data')
        assert str(OUTPUTS_DIR).endswith('outputs')


class TestCoordinateValidation:
    """Test coordinate validation functions"""
    
    def test_valid_bhutan_coordinates(self):
        """Test that valid Bhutan coordinates pass validation"""
        from utils import validate_coordinates
        
        df = pd.DataFrame({
            'latitude': [26.5, 27.0, 26.8, 26.45],
            'longitude': [90.0, 90.5, 91.0, 89.8]
        })
        
        cleaned, report = validate_coordinates(
            df,
            bbox=STUDY_AREA_BBOX
        )
        
        # All coordinates should be within Bhutan
        assert report['final_rows'] == 4
        assert report['invalid_coordinates_removed'] == 0
    
    def test_invalid_coordinates_removed(self):
        """Test that invalid coordinates (0,0) are removed"""
        from utils import validate_coordinates
        
        df = pd.DataFrame({
            'latitude': [0.0, 26.5, 0.001],  # (0,0) and near-zero
            'longitude': [0.0, 90.0, 0.001]
        })
        
        cleaned, report = validate_coordinates(
            df,
            bbox=STUDY_AREA_BBOX
        )
        
        assert report['invalid_coordinates_removed'] >= 2
        assert report['final_rows'] <= 2
    
    def test_out_of_bounds_removed(self):
        """Test that coordinates outside study area are removed"""
        from utils import validate_coordinates
        
        df = pd.DataFrame({
            'latitude': [26.5, 30.0, -25.0, 26.7],  # One outside Bhutan
            'longitude': [90.0, 95.0, 28.0, 90.5]   # South Africa coordinates
        })
        
        cleaned, report = validate_coordinates(
            df,
            bbox=STUDY_AREA_BBOX
        )
        
        assert report['out_of_bounds_removed'] >= 2
        assert report['final_rows'] <= 2
    
    def test_south_africa_coordinates_rejected(self):
        """Test that South Africa coordinates are rejected"""
        from utils import validate_coordinates
        
        # Simulate the problematic data
        df = pd.DataFrame({
            'latitude': [-25.73, -25.74, -25.72],  # South Africa
            'longitude': [28.22, 28.23, 28.21]
        })
        
        cleaned, report = validate_coordinates(
            df,
            bbox=STUDY_AREA_BBOX
        )
        
        # All should be removed (outside Bhutan)
        assert report['out_of_bounds_removed'] == 3
        assert report['final_rows'] == 0


class TestSpeedValidation:
    """Test speed validation functions"""
    
    def test_reasonable_speed_accepted(self):
        """Test that reasonable elephant speeds are accepted"""
        from utils import validate_speed
        
        # Create data with reasonable speeds (< 15 km/h)
        df = pd.DataFrame({
            'latitude': [26.5, 26.501, 26.502],  # ~111m per 0.001°
            'longitude': [90.0, 90.001, 90.002],
            'datetime': pd.to_datetime([
                '2024-01-01 10:00',
                '2024-01-01 11:00',
                '2024-01-01 12:00'
            ])
        })
        
        cleaned, report = validate_speed(
            df,
            max_speed_kmh=15
        )
        
        # All should pass (speeds are very low)
        assert report['speed_violations_removed'] == 0
    
    def test_high_speed_violations_removed(self):
        """Test that biologically impossible speeds are removed"""
        from utils import validate_speed
        
        # Create data with impossible speed (>100 km/h)
        df = pd.DataFrame({
            'latitude': [26.5, 27.5],  # ~111 km apart
            'longitude': [90.0, 90.0],
            'datetime': pd.to_datetime([
                '2024-01-01 10:00',
                '2024-01-01 11:00'  # 1 hour apart = 111 km/h!
            ])
        })
        
        cleaned, report = validate_speed(
            df,
            max_speed_kmh=15
        )
        
        assert report['speed_violations_removed'] > 0


class TestDataQuality:
    """Test data quality checking functions"""
    
    def test_dataframe_quality_check(self):
        """Test dataframe quality assessment"""
        from utils import check_dataframe_quality
        
        df = pd.DataFrame({
            'id': ['A', 'B', 'C', None],
            'latitude': [26.5, 26.6, None, 26.8],
            'longitude': [90.0, 90.1, 90.2, 90.3]
        })
        
        report = check_dataframe_quality(
            df,
            required_columns=['id', 'latitude', 'longitude']
        )
        
        assert report['n_rows'] == 4
        assert report['n_columns'] == 3
        assert report['required_columns_present'] == True
        assert report['null_counts']['id'] == 1
        assert report['null_counts']['latitude'] == 1
        assert 0 < report['quality_score'] < 1
    
    def test_missing_columns_detected(self):
        """Test that missing columns are detected"""
        from utils import check_dataframe_quality
        
        df = pd.DataFrame({
            'id': ['A', 'B', 'C'],
            'latitude': [26.5, 26.6, 26.7]
        })
        
        report = check_dataframe_quality(
            df,
            required_columns=['id', 'latitude', 'longitude', 'datetime']
        )
        
        assert report['required_columns_present'] == False
        assert 'longitude' in report['missing_columns']
        assert 'datetime' in report['missing_columns']


class TestParseCoordinate:
    """Test coordinate parsing from raw GPS data"""
    
    def test_parse_valid_coordinate(self):
        """Test parsing valid coordinate strings"""
        from utils import parse_coordinate
        
        # Test various formats
        assert parse_coordinate("26.5N") == 26.5
        assert parse_coordinate("90.5E") == 90.5
        assert parse_coordinate("26.5") == 26.5
    
    def test_parse_coordinate_with_encoding_issues(self):
        """Test parsing coordinates with encoding artifacts"""
        from utils import parse_coordinate
        
        # Simulate encoding issues from GPS collar data
        assert parse_coordinate("25.730593S") is not None
        assert parse_coordinate("028.219198E") is not None
    
    def test_parse_invalid_coordinate(self):
        """Test parsing invalid coordinate strings"""
        from utils import parse_coordinate
        
        assert parse_coordinate("") is None
        assert parse_coordinate("(-)") is None
        assert parse_coordinate(None) is None
        assert parse_coordinate("abc") is None


class TestDateTimeParsing:
    """Test datetime parsing functions"""
    
    def test_parse_datetime_string(self):
        """Test parsing datetime strings"""
        from utils import parse_datetime
        
        dt = parse_datetime("2024-01-01 10:00:00")
        assert dt.year == 2024
        assert dt.month == 1
        assert dt.day == 1
        assert dt.hour == 10
    
    def test_parse_datetime_series(self):
        """Test parsing datetime series"""
        from utils import parse_datetime
        
        series = pd.Series(["2024-01-01 10:00:00", "2024-01-02 11:00:00"])
        parsed = parse_datetime(series)
        
        assert len(parsed) == 2
        assert parsed.iloc[0].year == 2024


# Run tests
if __name__ == "__main__":
    pytest.main([__file__, "-v"])
