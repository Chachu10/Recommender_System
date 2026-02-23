# Movie Recommendation Models

This directory contains model training, evaluation, and comparison code.

---

## 📂 Structure
```
models/
├── matrix_factorization/     # Matrix Factorization model (SVD-based CF)
│   └── model.py
├── hybrid/                  # Hybrid Content + Collaborative model
│   └── model.py
├── train.py                 # Train both models
├── evaluate.py              # Evaluate on test set
├── README.md
```

---

## 🧠 Models
1. **Matrix Factorization**
   - Approach: SVD-based collaborative filtering
   - Strengths: Fast inference, effective on sparse ratings
   - Weakness: Cold start problem

2. **Hybrid Model**
   - Approach: Combines collaborative filtering with content metadata
   - Strengths: Handles cold start, uses movie features
   - Weakness: Slower training/inference

---

## ▶️ Usage
### Train (via pipeline)
```bash
python -m pipeline.cli run-all
```
- Loads data from `data/processed/run_*/`
- Trains Matrix Factorization model
- Saves artifacts in `models/`

### Evaluate (via pipeline)
```bash
python -m pipeline.cli evaluate --processed_dir data/processed/run_20250101-120000 --model_path models/matrix_factorization_model.pkl
```
- Computes accuracy metrics
- Logs training time & inference latency  
- Outputs comparison tables + plots

---

## 📊 Model Comparison
Metrics (aligned with course rubric):
1. **Accuracy** – RMSE, MAE, MSE, Precision@20, Recall@20, F1-Score
2. **Training Cost** – wall-clock time, peak memory
3. **Inference Cost** – avg. latency per request
4. **Model Size** – on-disk MB of artifact

**Outputs**
- `model_comparison.csv` – summary table
- `detailed_model_comparison.csv` – per-metric results
- `model_comparison_plots.png` – visualizations
- `models/matrix_factorization_model.pkl` – trained model

---

## 🔗 Production
- Model loaded by `serve.py` for API serving
- Cold-start fallback for unknown users
- Telemetry collection for online evaluation
