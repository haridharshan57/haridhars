import os
import io
import pandas as pd
from flask import Flask, request, jsonify, send_file, send_from_directory
from backend.ml_engine import PilotSafetyMLEngine
from backend.data_cleaner import AutomatedDataCleaner, read_uploaded_file

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
FRONTEND_DIR = os.path.join(BASE_DIR, 'frontend')
DATASET_PATH = os.path.join(BASE_DIR, 'pilot_stress_dataset_2000.csv')

app = Flask(__name__, static_folder=FRONTEND_DIR)

# Initialize Engine and Cleaner
ml_engine = PilotSafetyMLEngine()

# Train model on startup if not present
if not ml_engine.load():
    print("[Server Startup] Training ML models on sample dataset...")
    ml_engine.train(DATASET_PATH)
else:
    print("[Server Startup] Trained ML models loaded successfully.")

cleaner = AutomatedDataCleaner()


@app.route('/')
def index():
    return send_from_directory(FRONTEND_DIR, 'index.html')


@app.route('/<path:path>')
def serve_static(path):
    if os.path.exists(os.path.join(FRONTEND_DIR, path)):
        return send_from_directory(FRONTEND_DIR, path)
    return send_from_directory(FRONTEND_DIR, 'index.html')


@app.route('/api/model-info', methods=['GET'])
def model_info():
    """Returns model accuracies and feature importances."""
    return jsonify({
        'status': 'success',
        'metrics': ml_engine.metrics
    })


@app.route('/api/sample-data', methods=['GET'])
def get_sample_data():
    """Serves sample data for rapid testing."""
    if os.path.exists(DATASET_PATH):
        df_sample = pd.read_csv(DATASET_PATH).head(100)
        return jsonify({
            'status': 'success',
            'filename': 'pilot_stress_dataset_2000.csv',
            'data': df_sample.to_dict(orient='records')
        })
    return jsonify({'status': 'error', 'message': 'Sample dataset not found'}), 404


@app.route('/api/download-sample', methods=['GET'])
def download_sample():
    """Downloads sample CSV dataset."""
    if os.path.exists(DATASET_PATH):
        return send_file(
            DATASET_PATH,
            mimetype='text/csv',
            as_attachment=True,
            download_name='aviation_safety_pilot_telemetry_sample.csv'
        )
    return jsonify({'status': 'error', 'message': 'File not found'}), 404


@app.route('/api/upload', methods=['POST'])
def handle_upload():
    """Processes uploaded Excel/CSV file: cleans data & runs ML predictions."""
    if 'file' not in request.files:
        return jsonify({'status': 'error', 'message': 'No file uploaded'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'status': 'error', 'message': 'No selected file'}), 400

    try:
        file_bytes = file.read()
        df_raw = read_uploaded_file(file_bytes, file.filename)

        # 1. Automated Data Cleaning
        df_cleaned, cleaning_summary = cleaner.clean_dataset(df_raw)

        # 2. ML Prediction Engine
        df_predicted = ml_engine.predict_dataframe(df_cleaned)

        # 3. Aggregated Analytics & KPIs
        total_pilots = len(df_predicted)
        critical_count = int((df_predicted['Risk_Status'] == 'CRITICAL').sum())
        high_risk_count = int((df_predicted['Risk_Status'] == 'HIGH RISK').sum())
        avg_hr = round(float(df_predicted['Heart_Rate_BPM'].mean()), 1) if 'Heart_Rate_BPM' in df_predicted.columns else 0
        avg_hrv = round(float(df_predicted['HRV_ms'].mean()), 1) if 'HRV_ms' in df_predicted.columns else 0
        avg_risk = round(float(df_predicted['Safety_Risk_Score'].mean()), 1)

        # Breakdown distributions
        stress_dist = df_predicted['Predicted_Stress_Level'].value_counts().to_dict()
        fatigue_dist = df_predicted['Predicted_Fatigue_Level'].value_counts().to_dict()
        risk_dist = df_predicted['Risk_Status'].value_counts().to_dict()

        # Scatter/Correlation sample data (limit to 200 points for UI performance)
        df_chart = df_predicted.head(200)
        chart_points = df_chart[['Pilot_ID', 'Flight_Hours', 'Safety_Risk_Score', 'Heart_Rate_BPM', 'HRV_ms', 'Risk_Status']].to_dict(orient='records')

        records = df_predicted.to_dict(orient='records')

        return jsonify({
            'status': 'success',
            'filename': file.filename,
            'kpis': {
                'total_pilots': total_pilots,
                'critical_count': critical_count,
                'high_risk_count': high_risk_count,
                'avg_heart_rate': avg_hr,
                'avg_hrv': avg_hrv,
                'avg_risk_score': avg_risk
            },
            'cleaning_summary': cleaning_summary,
            'distributions': {
                'stress': stress_dist,
                'fatigue': fatigue_dist,
                'risk': risk_dist
            },
            'chart_points': chart_points,
            'records': records
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/predict-single', methods=['POST'])
def predict_single_pilot():
    """Live risk calculator for single pilot simulator."""
    try:
        data = request.json
        if not data:
            return jsonify({'status': 'error', 'message': 'Invalid JSON body'}), 400

        result = ml_engine.predict_single(data)
        return jsonify({
            'status': 'success',
            'prediction': result
        })
    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


@app.route('/api/export', methods=['POST'])
def export_excel():
    """Generates multi-tab Excel spreadsheet from processed data."""
    try:
        payload = request.json
        records = payload.get('records', [])
        audit_logs = payload.get('audit_logs', [])

        if not records:
            return jsonify({'status': 'error', 'message': 'No data available for export'}), 400

        df_results = pd.DataFrame(records)
        df_audit = pd.DataFrame(audit_logs) if audit_logs else pd.DataFrame([{'Note': 'No cleaning adjustments were required.'}])

        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            # Sheet 1: Predictions & Risk Evaluation
            df_results.to_excel(writer, sheet_name='Predictions & Risk Evaluation', index=False)
            
            # Sheet 2: Cleaned Telemetry Data Only
            telemetry_cols = [c for c in df_results.columns if not c.startswith('Predicted_') and c not in ['Safety_Risk_Score', 'Risk_Status']]
            df_results[telemetry_cols].to_excel(writer, sheet_name='Cleaned Telemetry Data', index=False)
            
            # Sheet 3: Data Quality Audit Log
            df_audit.to_excel(writer, sheet_name='Data Quality Audit Log', index=False)

        output.seek(0)
        return send_file(
            output,
            mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            as_attachment=True,
            download_name='Aviation_Safety_Cleaned_Predictions_Report.xlsx'
        )

    except Exception as e:
        return jsonify({'status': 'error', 'message': str(e)}), 500


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
