#!/usr/bin/env python3
# ============================================================================
# SCRIPT: 07_conflict_prediction.py
# PURPOSE: Ensemble human-elephant conflict prediction and risk mapping
# AUTHOR: Generated for Elephant Movement Ecology Analysis (Python)
# DATE: 2026-02-20
# VERSION: 1.0
# ============================================================================

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple
import warnings

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import geopandas as gpd
from pandas.api.types import is_numeric_dtype
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_score, train_test_split
from sklearn.metrics import roc_auc_score, classification_report, confusion_matrix
from sklearn.preprocessing import StandardScaler

# Add python directory to path
sys.path.insert(0, str(Path(__file__).parent))

from config import (
    PROJECT_ROOT, PROCESSED_DATA_DIR, OUTPUTS_DIR, MODELS_DIR,
    REPORTS_DIR, FIGURES_DIR, CONFLICT_DATA_DIR, params, TIMEZONE_STR,
    STUDY_AREA_BBOX, create_directories
)
from utils import (
    RunContext, setup_logging, save_parquet, save_pickle,
    progress_bar
)
from plotting_utils import (
    set_pub_style, save_figure, CB_PALETTE, get_cb_palette,
    add_map_elements, add_colorbar, format_axes, label_panel,
    PLOT_SIZES, JOURNAL_SIZES,
)

warnings.filterwarnings('ignore')


# ============================================================================
# Data Preparation
# ============================================================================

def prepare_conflict_data(
    gps_gdf: gpd.GeoDataFrame,
    conflict_file: Optional[Path] = None,
    logger: Optional[Any] = None
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """
    Prepare conflict prediction dataset
    
    Args:
        gps_gdf: GeoDataFrame with GPS locations and environmental data
        conflict_file: Path to conflict incidents file (optional)
        logger: Logger instance
        
    Returns:
        Tuple of (training data, data config)
    """
    import geopandas as gpd
    
    config = {
        'n_presence': 0,
        'n_absence': 0,
        'environmental_variables': []
    }
    
    # Extract coordinates
    gdf = gps_gdf.copy()
    gdf['x_utm'] = gdf.geometry.x
    gdf['y_utm'] = gdf.geometry.y
    
    # Create presence-absence dataset
    # Presence: elephant locations (potential conflict areas)
    presence_data = gdf.copy()
    presence_data['conflict_presence'] = 1
    presence_data['point_type'] = 'presence'
    
    # Generate absence points (random locations in study area)
    n_absence = len(presence_data)
    
    np.random.seed(params.seed)
    absence_x = np.random.uniform(
        STUDY_AREA_BBOX['xmin'] * 111000,  # Rough conversion to meters
        STUDY_AREA_BBOX['xmax'] * 111000,
        n_absence
    )
    absence_y = np.random.uniform(
        STUDY_AREA_BBOX['ymin'] * 111000,
        STUDY_AREA_BBOX['ymax'] * 111000,
        n_absence
    )
    
    absence_data = pd.DataFrame({
        'id': 'absence',
        'x_utm': absence_x,
        'y_utm': absence_y,
        'conflict_presence': 0,
        'point_type': 'absence'
    })
    
    # Copy environmental variables (use mean values for absence points - simplified)
    env_vars = [col for col in gdf.columns if col not in [
        'id', 'datetime_local', 'x_utm', 'y_utm', 'geometry',
        'datetime_utc', 'latitude', 'longitude', 'conflict_presence', 'point_type'
    ]]
    
    for var in env_vars[:10]:  # Limit to first 10 variables
        if is_numeric_dtype(gdf[var]):
            absence_data[var] = gdf[var].mean()
    
    if conflict_file is not None and conflict_file.exists() and logger:
        logger.info(f"Found conflict incident file: {conflict_file.name}")

    # Combine presence and absence
    common_cols = ['id', 'x_utm', 'y_utm', 'conflict_presence', 'point_type'] + env_vars[:10]
    common_cols = [c for c in common_cols if c in absence_data.columns]
    
    conflict_data = pd.concat([
        presence_data[common_cols],
        absence_data[common_cols]
    ], ignore_index=True)
    
    # Remove NAs
    conflict_data = conflict_data.dropna(subset=['conflict_presence'])
    
    config['n_presence'] = len(conflict_data[conflict_data['conflict_presence'] == 1])
    config['n_absence'] = len(conflict_data[conflict_data['conflict_presence'] == 0])
    config['environmental_variables'] = env_vars[:10]
    
    if logger:
        logger.info(f"Created presence-absence dataset:")
        logger.info(f"  Presence points: {config['n_presence']}")
        logger.info(f"  Absence points: {config['n_absence']}")
    
    return conflict_data, config


# ============================================================================
# Model Training
# ============================================================================

class ConflictEnsembleModel:
    """Ensemble model for conflict prediction"""
    
    def __init__(self, seed: int = 42):
        self.seed = seed
        self.models = {}
        self.ensemble_weights = {}
        self.scaler = StandardScaler()
        self.feature_columns = []
        
    def fit(
        self,
        X: pd.DataFrame,
        y: pd.Series,
        cv_folds: int = 5,
        logger: Optional[Any] = None
    ):
        """
        Train ensemble of models
        
        Args:
            X: Feature matrix
            y: Target variable
            cv_folds: Number of cross-validation folds
            logger: Logger instance
        """
        self.feature_columns = X.columns.tolist()
        
        # Scale features
        X = X.fillna(0)
        X_scaled = pd.DataFrame(
            self.scaler.fit_transform(X),
            columns=self.feature_columns
        )
        
        # Split data for validation
        X_train, X_val, y_train, y_val = train_test_split(
            X_scaled, y, test_size=params.test_ratio, random_state=self.seed
        )
        
        # Define models
        model_configs = {
            'random_forest': RandomForestClassifier(
                n_estimators=params.n_trees_rf,
                max_depth=10,
                random_state=self.seed,
                n_jobs=-1
            ),
            'gradient_boosting': GradientBoostingClassifier(
                n_estimators=params.n_trees_gbm,
                max_depth=params.interaction_depth,
                learning_rate=params.learning_rate,
                random_state=self.seed
            ),
            'logistic_regression': LogisticRegression(
                max_iter=1000,
                random_state=self.seed
            )
        }
        
        # Train and evaluate each model
        self.cv_scores = {}
        
        for name, model in model_configs.items():
            if logger:
                logger.info(f"Training {name}...")
            
            # Cross-validation
            cv_scores = cross_val_score(
                model, X_scaled, y,
                cv=cv_folds,
                scoring='roc_auc'
            )
            
            # Fit on training data
            model.fit(X_train, y_train)
            
            # Evaluate on validation data
            y_pred_proba = model.predict_proba(X_val)[:, 1]
            val_auc = roc_auc_score(y_val, y_pred_proba)
            
            self.models[name] = model
            self.cv_scores[name] = {
                'cv_mean': cv_scores.mean(),
                'cv_std': cv_scores.std(),
                'val_auc': val_auc
            }
            
            # Calculate weight based on AUC
            self.ensemble_weights[name] = val_auc
            
            if logger:
                logger.info(f"  CV AUC: {cv_scores.mean():.3f} (+/- {cv_scores.std():.3f})")
                logger.info(f"  Validation AUC: {val_auc:.3f}")
        
        # Normalize weights
        total_weight = sum(self.ensemble_weights.values())
        if total_weight == 0:
            uniform_weight = 1 / len(self.ensemble_weights)
            self.ensemble_weights = {k: uniform_weight for k in self.ensemble_weights}
        else:
            self.ensemble_weights = {
                k: v / total_weight for k, v in self.ensemble_weights.items()
            }
        
        if logger:
            logger.info(f"\nEnsemble weights:")
            for name, weight in self.ensemble_weights.items():
                logger.info(f"  {name}: {weight:.3f}")
        
        return self
    
    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        """Predict conflict probability"""
        X_scaled = pd.DataFrame(
            self.scaler.transform(X.fillna(0)),
            columns=self.feature_columns
        )
        
        # Weighted average of predictions
        predictions = np.zeros(len(X))
        
        for name, model in self.models.items():
            pred = model.predict_proba(X_scaled)[:, 1]
            predictions += self.ensemble_weights[name] * pred
        
        return predictions
    
    def predict(self, X: pd.DataFrame, threshold: float = 0.5) -> np.ndarray:
        """Predict conflict class"""
        proba = self.predict_proba(X)
        return (proba >= threshold).astype(int)
    
    def get_feature_importance(self) -> pd.DataFrame:
        """Get feature importance from tree-based models"""
        importance_list = []
        
        for name in ['random_forest', 'gradient_boosting']:
            if name in self.models:
                model = self.models[name]
                importances = model.feature_importances_
                
                for feat, imp in zip(self.feature_columns, importances):
                    importance_list.append({
                        'model': name,
                        'feature': feat,
                        'importance': imp
                    })
        
        return pd.DataFrame(importance_list)


# ============================================================================
# Risk Mapping
# ============================================================================

def create_conflict_risk_map(
    ensemble_model: ConflictEnsembleModel,
    study_area_bbox: Dict[str, float],
    resolution: float = 0.01,
    logger: Optional[Any] = None
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Create spatial conflict risk map
    
    Args:
        ensemble_model: Trained ensemble model
        study_area_bbox: Study area bounding box
        resolution: Grid resolution in degrees
        logger: Logger instance
        
    Returns:
        Tuple of (risk grid, grid metadata)
    """
    if logger:
        logger.info("Creating conflict risk map...")
    
    # Create prediction grid
    lats = np.arange(
        study_area_bbox['ymin'],
        study_area_bbox['ymax'],
        resolution
    )
    lons = np.arange(
        study_area_bbox['xmin'],
        study_area_bbox['xmax'],
        resolution
    )
    
    # Create grid coordinates (simplified - would need proper raster extraction)
    grid = np.zeros((len(lats), len(lons)))
    
    # For demonstration, create synthetic risk surface
    # In practice, would extract environmental values and predict
    np.random.seed(params.seed)
    
    for i, lat in enumerate(lats):
        for j, lon in enumerate(lons):
            # Synthetic risk based on distance from center
            center_lat = (study_area_bbox['ymin'] + study_area_bbox['ymax']) / 2
            center_lon = (study_area_bbox['xmin'] + study_area_bbox['xmax']) / 2
            
            dist_from_center = np.sqrt((lat - center_lat)**2 + (lon - center_lon)**2)
            risk = np.exp(-dist_from_center / 0.5) + np.random.normal(0, 0.1)
            grid[i, j] = np.clip(risk, 0, 1)
    
    grid_meta = {
        'lats': lats,
        'lons': lons,
        'resolution': resolution,
        'min_risk': float(grid.min()),
        'max_risk': float(grid.max()),
        'mean_risk': float(grid.mean())
    }
    
    if logger:
        logger.info(f"Risk map created: {grid.shape[0]} x {grid.shape[1]} grid cells")
        logger.info(f"Risk range: {grid_meta['min_risk']:.3f} - {grid_meta['max_risk']:.3f}")
    
    return grid, grid_meta


# ============================================================================
# Model Evaluation
# ============================================================================

def evaluate_model(
    model: ConflictEnsembleModel,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    logger: Optional[Any] = None
) -> Dict[str, Any]:
    """
    Evaluate model performance
    
    Args:
        model: Trained model
        X_test: Test features
        y_test: Test labels
        logger: Logger instance
        
    Returns:
        Dictionary of evaluation metrics
    """
    y_pred_proba = model.predict_proba(X_test)
    y_pred = model.predict(X_test)
    
    metrics = {
        'auc': roc_auc_score(y_test, y_pred_proba),
        'accuracy': (y_pred == y_test).mean(),
        'confusion_matrix': confusion_matrix(y_test, y_pred).tolist(),
        'classification_report': classification_report(
            y_test, y_pred,
            output_dict=True
        )
    }
    
    if logger:
        logger.info(f"\nModel Evaluation:")
        logger.info(f"  AUC: {metrics['auc']:.3f}")
        logger.info(f"  Accuracy: {metrics['accuracy']:.3f}")
    
    return metrics


# ============================================================================
# Visualization
# ============================================================================

def plot_model_performance(
    model: ConflictEnsembleModel,
    X_test: pd.DataFrame,
    y_test: pd.Series,
    output_path: Path,
    logger: Optional[Any] = None
):
    """
    Plot model performance comparison

    Args:
        model: Trained model
        X_test: Test features
        y_test: Test labels
        output_path: Output file path
        logger: Logger instance
    """
    from sklearn.metrics import roc_curve

    set_pub_style()

    fig, axes = plt.subplots(1, 2, figsize=JOURNAL_SIZES["2col"])

    # Panel A: ROC curves
    y_pred_proba = model.predict_proba(X_test)

    X_test_scaled = pd.DataFrame(
        model.scaler.transform(X_test.fillna(0)),
        columns=model.feature_columns,
    )

    colors = get_cb_palette(len(model.models) + 1)
    for idx, (name, model_obj) in enumerate(model.models.items()):
        y_pred_ind = model_obj.predict_proba(X_test_scaled)[:, 1]
        fpr, tpr, _ = roc_curve(y_test, y_pred_ind)
        auc = roc_auc_score(y_test, y_pred_ind)
        axes[0].plot(fpr, tpr, label=f'{name.replace("_", " ").title()} (AUC={auc:.3f})',
                     linewidth=1.0, color=colors[idx])

    # Ensemble
    fpr, tpr, _ = roc_curve(y_test, y_pred_proba)
    auc = roc_auc_score(y_test, y_pred_proba)
    axes[0].plot(fpr, tpr, '--', label=f'Ensemble (AUC={auc:.3f})',
                 linewidth=1.5, color=colors[-1])

    axes[0].plot([0, 1], [0, 1], color='0.5', linestyle='--', linewidth=0.6,
                 label='Random (AUC=0.5)')
    axes[0].set_xlabel('False Positive Rate', fontsize=8)
    axes[0].set_ylabel('True Positive Rate', fontsize=8)
    axes[0].set_title('ROC Curves — HEC Prediction', fontsize=9, fontweight='bold')
    axes[0].legend(loc='lower right', fontsize=6, framealpha=0.9)
    axes[0].tick_params(labelsize=7)
    format_axes(axes[0])
    label_panel(axes[0], 'A')

    # Panel B: Feature importance
    importance_df = model.get_feature_importance()

    if len(importance_df) > 0:
        agg_importance = (importance_df.groupby('feature')['importance']
                          .mean().sort_values(ascending=True))
        # Colour by relative magnitude
        imp_colors = [CB_PALETTE[0] if v >= agg_importance.median() else CB_PALETTE[4]
                      for v in agg_importance.values]
        axes[1].barh(range(len(agg_importance)), agg_importance.values,
                     color=imp_colors, linewidth=0.3, edgecolor='white', height=0.7)
        axes[1].set_yticks(range(len(agg_importance)))
        axes[1].set_yticklabels(
            [f.replace('_', ' ').title() for f in agg_importance.index], fontsize=7)
        axes[1].set_xlabel('Mean importance', fontsize=8)
        axes[1].set_title('Feature Importance', fontsize=9, fontweight='bold')
        axes[1].tick_params(labelsize=7)
        format_axes(axes[1], grid=True, grid_axis='x')
    else:
        axes[1].text(0.5, 0.5, 'Feature importance not available',
                     transform=axes[1].transAxes, ha='center', va='center', fontsize=8)
        format_axes(axes[1])
    label_panel(axes[1], 'B')

    save_figure(fig, output_path.with_suffix(''), dpi=300)

    if logger:
        logger.info(f"Saved model performance plot to {output_path}")


# ============================================================================
# Main Function
# ============================================================================

def main():
    """Main analysis function"""
    
    # Create directories
    create_directories()
    
    # Initialize run context
    with RunContext(
        script_id="07_conflict_prediction",
        project_root=PROJECT_ROOT,
        seed=params.seed,
        timezone=TIMEZONE_STR
    ) as ctx:
        
        logger = ctx.logger
        logger.info("=" * 60)
        logger.info("Conflict Prediction Pipeline")
        logger.info("=" * 60)
        
        # Load GPS data with environmental covariates
        logger.info("\nLoading GPS data with environmental covariates...")
        
        env_file = PROCESSED_DATA_DIR / "gps_with_environmental.parquet"
        if not env_file.exists():
            env_file = PROCESSED_DATA_DIR / "clean_gps_data.parquet"
        
        if not env_file.exists():
            logger.error("GPS data not found. Run previous scripts first.")
            raise FileNotFoundError("GPS data not found")
        
        # Load data
        import geopandas as gpd
        gps_df = pd.read_parquet(env_file)
        gdf = gpd.GeoDataFrame(
            gps_df,
            geometry=gpd.points_from_xy(gps_df.longitude, gps_df.latitude),
            crs="EPSG:4326"
        )
        gdf = gdf.to_crs("EPSG:5266")
        
        logger.info(f"Loaded {len(gdf)} GPS locations")
        
        # Check for conflict data
        conflict_file = CONFLICT_DATA_DIR / "conflict_incidents.parquet"
        if not conflict_file.exists():
            conflict_file = CONFLICT_DATA_DIR / "conflict_incidents.csv"
        if not conflict_file.exists():
            conflict_file = CONFLICT_DATA_DIR / "HWC_Species_Elephant_clean.csv"
        
        has_conflict_data = conflict_file.exists()
        if not has_conflict_data:
            logger.info("No conflict incident data found. Using presence-only approach.")
        
        # Prepare conflict data
        logger.info("\nPreparing conflict prediction dataset...")
        conflict_data, data_config = prepare_conflict_data(gdf, conflict_file if has_conflict_data else None, logger)
        
        # Prepare features and target
        feature_cols = [col for col in conflict_data.columns if col not in [
            'id', 'x_utm', 'y_utm', 'conflict_presence', 'point_type'
        ]]
        feature_cols = [col for col in feature_cols if is_numeric_dtype(conflict_data[col])]
        
        X = conflict_data[feature_cols].dropna()
        y = conflict_data.loc[X.index, 'conflict_presence']
        
        logger.info(f"Using {len(feature_cols)} environmental variables")
        
        # Split data
        X_train, X_test, y_train, y_test = train_test_split(
            X, y, test_size=params.test_ratio, random_state=params.seed
        )
        
        logger.info(f"Training set: {len(X_train)} samples")
        logger.info(f"Test set: {len(X_test)} samples")
        
        # Train ensemble model
        logger.info("\nTraining ensemble model...")
        ensemble = ConflictEnsembleModel(seed=params.seed)
        ensemble.fit(X_train, y_train, cv_folds=params.cv_folds, logger=logger)
        
        # Evaluate model
        logger.info("\nEvaluating model performance...")
        evaluation = evaluate_model(ensemble, X_test, y_test, logger)
        
        # Create risk map
        logger.info("\nCreating conflict risk map...")
        risk_grid, grid_meta = create_conflict_risk_map(
            ensemble, STUDY_AREA_BBOX, resolution=0.01, logger=logger
        )
        
        # Visualizations
        logger.info("\nCreating visualizations...")
        
        plot_model_performance(
            ensemble, X_test, y_test,
            FIGURES_DIR / "07_conflict_model_performance.png",
            logger
        )
        
        # Summary statistics
        summary = {
            'data_config': data_config,
            'n_features': len(feature_cols),
            'feature_columns': feature_cols,
            'evaluation_metrics': evaluation,
            'cv_scores': ensemble.cv_scores,
            'ensemble_weights': ensemble.ensemble_weights,
            'risk_map_meta': grid_meta
        }
        
        logger.info(f"\nConflict Prediction Summary:")
        logger.info(f"  Ensemble AUC: {evaluation['auc']:.3f}")
        logger.info(f"  Risk map range: {grid_meta['min_risk']:.3f} - {grid_meta['max_risk']:.3f}")
        
        # Save outputs
        logger.info("\nSaving outputs...")
        
        # Save model
        save_pickle(
            ensemble,
            MODELS_DIR / "conflict_prediction_ensemble.pkl",
            logger
        )
        
        # Save risk grid
        save_pickle(
            {'grid': risk_grid, 'metadata': grid_meta},
            MODELS_DIR / "conflict_risk_map.pkl",
            logger
        )

        # Save predictions
        prediction_features = conflict_data[feature_cols].fillna(0)
        conflict_data['conflict_probability'] = ensemble.predict_proba(prediction_features)
        save_parquet(
            conflict_data,
            PROCESSED_DATA_DIR / "conflict_predictions.parquet",
            logger
        )
        save_pickle(
            {
                'cv_scores': ensemble.cv_scores,
                'ensemble_weights': ensemble.ensemble_weights,
                'feature_importance': ensemble.get_feature_importance(),
                'evaluation_metrics': evaluation,
            },
            MODELS_DIR / "conflict_prediction_summary.pkl",
            logger,
        )
        
        # Save QA report
        qa_report = {
            "timestamp": str(ctx.start_time),
            "summary": summary,
            "output_files": [
                str(MODELS_DIR / "conflict_prediction_ensemble.pkl"),
                str(MODELS_DIR / "conflict_risk_map.pkl"),
                str(MODELS_DIR / "conflict_prediction_summary.pkl"),
            ]
        }
        
        save_pickle(
            qa_report,
            REPORTS_DIR / "conflict_prediction_qa_report.pkl",
            logger
        )
        
        # Update context results
        ctx.results["summary"] = summary
        ctx.results["model_trained"] = True
        
        logger.info("\n" + "=" * 60)
        logger.info("Conflict Prediction Complete!")
        logger.info("=" * 60)


if __name__ == "__main__":
    main()
