# Pipeline

End-to-end ML pipeline for data preprocessing, model training, and evaluation.

## Usage
```bash
# Run complete pipeline
python -m pipeline.cli run-all

# Individual steps
python -m pipeline.cli preprocess
python -m pipeline.cli train --processed_dir data/processed/run_20250101-120000
python -m pipeline.cli evaluate --processed_dir data/processed/run_20250101-120000 --model_path models/matrix_factorization_model.pkl
```

## Pipeline Steps
1. **Preprocess**: Extract data from SQLite → Parquet files
2. **Train**: Train Matrix Factorization model with drift detection
3. **Evaluate**: Generate accuracy metrics and comparison reports

## Outputs
- `data/processed/run_*/` - Processed datasets
- `models/matrix_factorization_model.pkl` - Trained model
- `reports/eval_*.json` - Evaluation metrics
- `models/baseline_metrics.json` - Drift detection baseline

## Environment Variables
- `DB_PATH` - SQLite database path
- `PROCESSED_DIR` - Processed data directory
- `MODELS_DIR` - Model artifacts directory
- `REPORTS_DIR` - Evaluation reports directory
