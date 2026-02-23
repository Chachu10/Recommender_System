# Milestone 4: Analysis Scripts

This directory contains analysis scripts for fairness, security, and feedback loop analysis.

## Scripts

### `fairness_analysis.py`

Performs systematic fairness analysis:
1. Identifies fairness harms
2. Explores data bias
3. Identifies protected attributes
4. Negotiates conflicting fairness goals
5. Considers fairness vs. other system goals
6. Defines fairness requirements
7. Analyzes telemetry data for fairness violations

**Usage**:
```bash
python analysis/fairness_analysis.py
```

**Output**: `reports/fairness/fairness_analysis_*.json`

### `security_analysis.py`

Performs security analysis using threat modeling:
1. Creates data flow diagram
2. Identifies attack surfaces
3. Performs STRIDE threat modeling
4. Identifies security issues
5. Analyzes telemetry data for attack detection

**Usage**:
```bash
python analysis/security_analysis.py
```

**Output**: `reports/security/security_analysis_*.json`

### `feedback_loop_analysis.py`

Performs feedback loop analysis using world-vs-machine framework:
1. Applies world-vs-machine framework
2. Identifies feedback loops
3. Analyzes assumptions under different conditions
4. Analyzes telemetry data for feedback loop detection

**Usage**:
```bash
python analysis/feedback_loop_analysis.py
```

**Output**: `reports/feedback_loops/feedback_loop_analysis_*.json`

## Requirements

All scripts require:
- `pandas`
- `numpy`
- `matplotlib`
- `seaborn`
- Access to telemetry data in `data/telemetry/events/*.jsonl`
- Access to database in `data/collected/movie_data.db` (for some analyses)

## Report

See `MILESTONE4_REPORT.md` in the project root for the comprehensive report covering all analyses.


