import pandas as pd
import numpy as np
import io


VALID_BOUNDS = {
    'Age': (18, 75, 'Median'),
    'Experience_Years': (0, 50, 'Cap'),
    'Heart_Rate_BPM': (40, 200, 'Cap'),
    'HRV_ms': (5, 180, 'Cap'),
    'Respiration_Rate': (6, 45, 'Cap'),
    'Body_Temperature_C': (35.0, 42.0, 'Median'),
    'GSR_uS': (0.1, 30.0, 'Cap'),
    'EEG_Alpha': (1.0, 40.0, 'Cap'),
    'EEG_Beta': (1.0, 50.0, 'Cap'),
    'Eye_Blink_Rate': (1, 60, 'Cap'),
    'Flight_Hours': (0.1, 24.0, 'Cap')
}

DEFAULT_WEATHER = 'Clear'


class AutomatedDataCleaner:
    def __init__(self):
        pass

    def clean_dataset(self, df_raw):
        """Clean dataset and produce detailed audit trail."""
        df = df_raw.copy()
        audit_logs = []
        missing_count = 0
        outliers_count = 0
        total_cells = df.shape[0] * df.shape[1]

        # Standardize column names (strip whitespace, case insensitive match if needed)
        column_mapping = {c: c.strip() for c in df.columns}
        df.rename(columns=column_mapping, inplace=True)

        # Generate Pilot_ID if missing
        if 'Pilot_ID' not in df.columns:
            df['Pilot_ID'] = [f"P{i+1:04d}" for i in range(len(df))]
            audit_logs.append({
                'row': 'All',
                'column': 'Pilot_ID',
                'original': 'Missing',
                'cleaned': 'Generated P0001...',
                'reason': 'Generated missing primary key'
            })

        # Process Weather Condition
        if 'Weather_Condition' in df.columns:
            null_weather = df['Weather_Condition'].isnull()
            if null_weather.any():
                missing_count += null_weather.sum()
                df['Weather_Condition'] = df['Weather_Condition'].fillna(DEFAULT_WEATHER)
                audit_logs.append({
                    'row': f"{null_weather.sum()} rows",
                    'column': 'Weather_Condition',
                    'original': 'NaN',
                    'cleaned': DEFAULT_WEATHER,
                    'reason': 'Imputed missing weather condition with default'
                })
        else:
            df['Weather_Condition'] = DEFAULT_WEATHER

        # Process Numerical Telemetry Columns
        for col, (min_val, max_val, strategy) in VALID_BOUNDS.items():
            if col in df.columns:
                # Convert to numeric
                df[col] = pd.to_numeric(df[col], errors='coerce')
                
                # Check missing values
                null_mask = df[col].isnull()
                if null_mask.any():
                    col_missing = int(null_mask.sum())
                    missing_count += col_missing
                    median_val = df[col].median() if not df[col].dropna().empty else (min_val + max_val) / 2
                    if col in ['Age', 'Experience_Years', 'Heart_Rate_BPM', 'Respiration_Rate', 'Eye_Blink_Rate']:
                        median_val = round(median_val)
                    else:
                        median_val = round(float(median_val), 2)

                    df.loc[null_mask, col] = median_val
                    audit_logs.append({
                        'row': f"{col_missing} rows",
                        'column': col,
                        'original': 'NaN / Invalid',
                        'cleaned': median_val,
                        'reason': f'Imputed missing values using median ({median_val})'
                    })

                # Check Outliers (Outside physiologically valid bounds)
                low_mask = df[col] < min_val
                high_mask = df[col] > max_val
                outlier_rows = low_mask | high_mask
                if outlier_rows.any():
                    col_outliers = int(outlier_rows.sum())
                    outliers_count += col_outliers
                    for idx in df[outlier_rows].index[:10]: # Log first 10 examples
                        orig = df.loc[idx, col]
                        capped = min_val if orig < min_val else max_val
                        audit_logs.append({
                            'row': f"Row {idx+1} ({df.loc[idx, 'Pilot_ID']})",
                            'column': col,
                            'original': float(orig),
                            'cleaned': float(capped),
                            'reason': f'Capped extreme outlier to valid range [{min_val}, {max_val}]'
                        })

                    # Apply capping
                    df[col] = df[col].clip(lower=min_val, upper=max_val)

        # Calculate Data Cleaning Quality Score (0 - 100%)
        cleaned_cells = missing_count + outliers_count
        quality_score = round(max(0.0, 100.0 - (cleaned_cells / max(1, total_cells) * 100 * 5)), 1)

        summary = {
            'total_rows': len(df),
            'total_columns': len(df.columns),
            'missing_values_fixed': missing_count,
            'outliers_corrected': outliers_count,
            'data_quality_score': quality_score,
            'audit_logs': audit_logs
        }

        return df, summary


def read_uploaded_file(file_bytes, filename):
    """Read bytes from Excel or CSV upload."""
    ext = filename.split('.')[-1].lower()
    if ext in ['xlsx', 'xls']:
        df = pd.read_excel(io.BytesIO(file_bytes))
    elif ext == 'csv':
        df = pd.read_csv(io.BytesIO(file_bytes))
    else:
        raise ValueError(f"Unsupported file extension: .{ext}")
    return df
