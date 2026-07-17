import os
import sys
import webbrowser
from threading import Timer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.append(BASE_DIR)

from backend.ml_engine import PilotSafetyMLEngine
from backend.app import app

DATASET_PATH = os.path.join(BASE_DIR, 'pilot_stress_dataset_2000.csv')


def open_browser():
    webbrowser.open_new('http://localhost:5000')


def main():
    print("=" * 70)
    print("  AVIA-SAFETY AI: ML & Psychophysiological Telemetry Web Application")
    print("=" * 70)

    # Train / Validate ML Engine
    ml_engine = PilotSafetyMLEngine()
    if not ml_engine.load():
        print("\n[ML Setup] Training Stress & Fatigue Classifiers on dataset...")
        metrics = ml_engine.train(DATASET_PATH)
        print(f"[ML Setup] Models Trained Successfully! Stress Acc: {metrics['stress_accuracy']}%, Fatigue Acc: {metrics['fatigue_accuracy']}%")
    else:
        print("[ML Setup] Pre-trained models loaded successfully.")

    print("\n[Server] Starting Aviation Safety Web Server on http://localhost:5000 ...")
    
    # Auto-open browser in 1.5 seconds
    Timer(1.5, open_browser).start()

    # Launch Flask App
    app.run(host='0.0.0.0', port=5000, debug=False)


if __name__ == '__main__':
    main()
