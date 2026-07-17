import os
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier, GradientBoostingClassifier
from sklearn.preprocessing import LabelEncoder, StandardScaler
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report
import joblib

MODEL_DIR = os.path.join(os.path.dirname(__file__), 'models')
os.makedirs(MODEL_DIR, exist_ok=True)

MODEL_PATH_STRESS = os.path.join(MODEL_DIR, 'stress_model.pkl')
MODEL_PATH_FATIGUE = os.path.join(MODEL_DIR, 'fatigue_model.pkl')
SCALER_PATH = os.path.join(MODEL_DIR, 'scaler.pkl')
ENCODER_PATH = os.path.join(MODEL_DIR, 'weather_encoder.pkl')
METRICS_PATH = os.path.join(MODEL_DIR, 'metrics.pkl')

NUMERICAL_FEATURES = [
    'Age', 'Experience_Years', 'Heart_Rate_BPM', 'HRV_ms', 
    'Respiration_Rate', 'Body_Temperature_C', 'GSR_uS', 
    'EEG_Alpha', 'EEG_Beta', 'Eye_Blink_Rate', 'Flight_Hours'
]
CATEGORICAL_FEATURES = ['Weather_Condition']
ALL_FEATURES = NUMERICAL_FEATURES + CATEGORICAL_FEATURES


class PilotSafetyMLEngine:
    def __init__(self):
        self.stress_model = None
        self.fatigue_model = None
        self.scaler = None
        self.weather_encoder = None
        self.metrics = {}

    def train(self, dataset_path):
        """Train Stress and Fatigue ML Classifiers on dataset."""
        df = pd.read_csv(dataset_path)

        # Handle missing values if any in training set
        df = df.dropna(subset=['Stress_Level', 'Fatigue_Level'])
        for col in NUMERICAL_FEATURES:
            if col in df.columns:
                df[col] = df[col].fillna(df[col].median())

        # Fit Weather Encoder
        self.weather_encoder = LabelEncoder()
        if 'Weather_Condition' in df.columns:
            df['Weather_Encoded'] = self.weather_encoder.fit_transform(df['Weather_Condition'].astype(str))
        else:
            df['Weather_Encoded'] = 0

        feature_cols = NUMERICAL_FEATURES + ['Weather_Encoded']
        X = df[feature_cols]
        y_stress = df['Stress_Level']
        y_fatigue = df['Fatigue_Level']

        # Fit Scaler
        self.scaler = StandardScaler()
        X_scaled = self.scaler.fit_transform(X)

        # Train Stress Model (RandomForest)
        X_train_s, X_test_s, y_train_s, y_test_s = train_test_split(X_scaled, y_stress, test_size=0.2, random_state=42)
        self.stress_model = RandomForestClassifier(n_estimators=100, random_state=42)
        self.stress_model.fit(X_train_s, y_train_s)
        stress_acc = accuracy_score(y_test_s, self.stress_model.predict(X_test_s))

        # Train Fatigue Model (GradientBoosting)
        X_train_f, X_test_f, y_train_f, y_test_f = train_test_split(X_scaled, y_fatigue, test_size=0.2, random_state=42)
        self.fatigue_model = GradientBoostingClassifier(n_estimators=100, random_state=42)
        self.fatigue_model.fit(X_train_f, y_train_f)
        fatigue_acc = accuracy_score(y_test_f, self.fatigue_model.predict(X_test_f))

        # Feature Importance
        importances = self.stress_model.feature_importances_
        feature_importance_dict = dict(zip(feature_cols, [round(float(imp), 4) for imp in importances]))

        self.metrics = {
            'stress_accuracy': round(float(stress_acc) * 100, 2),
            'fatigue_accuracy': round(float(fatigue_acc) * 100, 2),
            'samples_trained': len(df),
            'feature_importances': feature_importance_dict
        }

        # Save Models
        joblib.dump(self.stress_model, MODEL_PATH_STRESS)
        joblib.dump(self.fatigue_model, MODEL_PATH_FATIGUE)
        joblib.dump(self.scaler, SCALER_PATH)
        joblib.dump(self.weather_encoder, ENCODER_PATH)
        joblib.dump(self.metrics, METRICS_PATH)

        print(f"[ML Engine] Training complete. Stress Acc: {self.metrics['stress_accuracy']}%, Fatigue Acc: {self.metrics['fatigue_accuracy']}%")
        return self.metrics

    def load(self):
        """Load trained models from disk if available."""
        if os.path.exists(MODEL_PATH_STRESS) and os.path.exists(MODEL_PATH_FATIGUE):
            self.stress_model = joblib.load(MODEL_PATH_STRESS)
            self.fatigue_model = joblib.load(MODEL_PATH_FATIGUE)
            self.scaler = joblib.load(SCALER_PATH)
            self.weather_encoder = joblib.load(ENCODER_PATH)
            self.metrics = joblib.load(METRICS_PATH)
            return True
        return False

    def predict_dataframe(self, df_input):
        """Given a cleaned input DataFrame, predict Stress, Fatigue, and Risk Score."""
        df = df_input.copy()

        # Prepare weather encoding
        if 'Weather_Condition' in df.columns:
            # Handle unknown weather categories gracefully
            known_classes = list(self.weather_encoder.classes_)
            df['Weather_Encoded'] = df['Weather_Condition'].astype(str).map(
                lambda x: self.weather_encoder.transform([x])[0] if x in known_classes else 0
            )
        else:
            df['Weather_Encoded'] = 0

        feature_cols = NUMERICAL_FEATURES + ['Weather_Encoded']

        # Ensure all columns exist
        for col in NUMERICAL_FEATURES:
            if col not in df.columns:
                df[col] = 0.0

        X = df[feature_cols]
        X_scaled = self.scaler.transform(X)

        stress_preds = self.stress_model.predict(X_scaled)
        fatigue_preds = self.fatigue_model.predict(X_scaled)
        stress_probs = self.stress_model.predict_proba(X_scaled)
        fatigue_probs = self.fatigue_model.predict_proba(X_scaled)

        # Compute Pilot Risk Score (0 - 100%)
        # Risk weights: High stress = 45%, High fatigue = 45%, Elevated HR/Low HRV = 10%
        risk_scores = []
        risk_levels = []

        stress_classes = list(self.stress_model.classes_)
        fatigue_classes = list(self.fatigue_model.classes_)

        for i in range(len(df)):
            s_p = stress_preds[i]
            f_p = fatigue_preds[i]
            hr = df['Heart_Rate_BPM'].iloc[i] if 'Heart_Rate_BPM' in df.columns else 80
            hrv = df['HRV_ms'].iloc[i] if 'HRV_ms' in df.columns else 50

            # Base risk from predicted stress level
            s_score = 90 if s_p == 'High' else (50 if s_p == 'Medium' else 15)
            f_score = 90 if f_p == 'High' else (50 if f_p == 'Medium' else 15)

            # Physiological penalty
            hr_penalty = max(0, (hr - 95) * 0.8)
            hrv_penalty = max(0, (40 - hrv) * 0.8)

            composite_risk = (s_score * 0.45) + (f_score * 0.45) + min(10, hr_penalty + hrv_penalty)
            composite_risk = float(np.clip(composite_risk, 5.0, 99.9))

            if composite_risk >= 75:
                level = 'CRITICAL'
            elif composite_risk >= 50:
                level = 'HIGH RISK'
            elif composite_risk >= 30:
                level = 'MODERATE RISK'
            else:
                level = 'LOW RISK'

            risk_scores.append(round(composite_risk, 1))
            risk_levels.append(level)

        rest_recommendations = []
        for lvl in risk_levels:
            if lvl == 'CRITICAL':
                rest_recommendations.append('12 Hours Minimum Rest Required')
            elif lvl == 'HIGH RISK':
                rest_recommendations.append('8 Hours Minimum Rest Required')
            elif lvl == 'MODERATE RISK':
                rest_recommendations.append('4 Hours Rest Recommended')
            else:
                rest_recommendations.append('Fit for Duty (Standard Rest)')

        df['Predicted_Stress_Level'] = stress_preds
        df['Predicted_Fatigue_Level'] = fatigue_preds
        df['Safety_Risk_Score'] = risk_scores
        df['Risk_Status'] = risk_levels
        df['Mandatory_Rest_Requirement'] = rest_recommendations

        return df

    def predict_single(self, sample_dict):
        """Predict risk metrics for a single pilot input dictionary."""
        df_single = pd.DataFrame([sample_dict])
        df_res = self.predict_dataframe(df_single)
        row = df_res.iloc[0]
        return {
            'predicted_stress': str(row['Predicted_Stress_Level']),
            'predicted_fatigue': str(row['Predicted_Fatigue_Level']),
            'safety_risk_score': float(row['Safety_Risk_Score']),
            'risk_status': str(row['Risk_Status']),
            'mandatory_rest_requirement': str(row['Mandatory_Rest_Requirement'])
        }


if __name__ == '__main__':
    # Test script directly
    csv_file = os.path.join(os.path.dirname(__file__), '..', 'pilot_stress_dataset_2000.csv')
    engine = PilotSafetyMLEngine()
    res = engine.train(csv_file)
    print("Test run completed:", res)
