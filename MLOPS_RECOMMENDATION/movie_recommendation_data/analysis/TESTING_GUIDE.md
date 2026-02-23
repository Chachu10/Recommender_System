# Testing Guide for Milestone 4 Analysis Scripts

This guide explains how to test the three analysis scripts for Milestone 4.

## Quick Start

### Option 1: Automated Test Script (Recommended)

The easiest way to test all scripts is using the automated test script:

```bash
cd movie_recommendation_data/analysis
python test_analyses.py
```

This script will:
1. Check if you have telemetry data and database
2. Create mock data if needed
3. Run all three analysis scripts
4. Verify outputs are generated
5. Print a summary

### Option 2: Manual Testing

If you prefer to test each script individually:

#### 1. Prepare Data

**Option A: Use Existing Data**

If you already have telemetry data and database:
- Telemetry: `movie_recommendation_data/data/telemetry/events/*.jsonl`
- Database: `movie_recommendation_data/data/collected/movie_data.db`

**Option B: Generate Mock Data**

```bash
cd movie_recommendation_data/analysis
python test_analyses.py
# This will create mock data if you don't have any
```

#### 2. Run Individual Analyses

```bash
# Fairness Analysis
cd movie_recommendation_data/analysis
python fairness_analysis.py

# Security Analysis
python security_analysis.py

# Feedback Loop Analysis
python feedback_loop_analysis.py
```

#### 3. Check Outputs

After running each script, check for generated reports:

```bash
# Fairness reports
ls movie_recommendation_data/reports/fairness/

# Security reports
ls movie_recommendation_data/reports/security/

# Feedback loop reports
ls movie_recommendation_data/reports/feedback_loops/
```

## Expected Outputs

### Fairness Analysis

**Console Output:**
- Fairness harms identification
- Data bias exploration results
- Protected attributes
- Fairness requirements
- Telemetry analysis results (HitRate@K by demographic)

**JSON Report:**
- Location: `reports/fairness/fairness_analysis_YYYYMMDD_HHMMSS.json`
- Contains: All analysis results, bias findings, fairness metrics

### Security Analysis

**Console Output:**
- Data flow diagram
- Attack surfaces
- STRIDE threat modeling
- Security issues
- Attack detection results

**JSON Report:**
- Location: `reports/security/security_analysis_YYYYMMDD_HHMMSS.json`
- Contains: Threat model, security issues, attack detection results

### Feedback Loop Analysis

**Console Output:**
- World-vs-machine framework
- Identified feedback loops
- Assumption analysis
- Feedback loop detection results

**JSON Report:**
- Location: `reports/feedback_loops/feedback_loop_analysis_YYYYMMDD_HHMMSS.json`
- Contains: Framework application, loop identification, detection results

## Troubleshooting

### Issue: "No telemetry data found"

**Solution**: The scripts will work with mock data. Run:
```bash
python test_analyses.py
```

This will create mock telemetry files in `data/telemetry/events/`.

### Issue: "Database not found"

**Solution**: The scripts will work with mock data. Run:
```bash
python test_analyses.py
```

This will create a mock database at `data/collected/movie_data.db`.

### Issue: Import errors

**Solution**: Make sure you're in the correct directory and have installed dependencies:
```bash
cd movie_recommendation_data
pip install -r requirements.txt
```

### Issue: "Insufficient data" warnings

**Solution**: This is expected if you have limited data. The scripts will still run and generate reports with available data. For more complete results, use the mock data generator:
```bash
python analysis/test_analyses.py
```

## Verifying Results

### Check JSON Reports

Each analysis generates a JSON report. You can inspect them:

```bash
# View fairness report
cat reports/fairness/fairness_analysis_*.json | python -m json.tool | head -50

# View security report
cat reports/security/security_analysis_*.json | python -m json.tool | head -50

# View feedback loop report
cat reports/feedback_loops/feedback_loop_analysis_*.json | python -m json.tool | head -50
```

### Expected Structure

**Fairness Report:**
```json
{
  "harms": {...},
  "bias_analysis": {...},
  "protected_attributes": [...],
  "requirements": [...],
  "fr1_analysis": {
    "requirement": "...",
    "analysis": {
      "by_gender": {...},
      "gender_parity_ratio": 0.85,
      "gender_parity_requirement_met": true
    }
  }
}
```

**Security Report:**
```json
{
  "data_flow": {...},
  "attack_surfaces": [...],
  "threat_modeling": {...},
  "security_issues": [...],
  "sec1_analysis": {
    "attack_detected": false,
    "attack_score": 0.01,
    "suspicious_user_count": 2
  }
}
```

**Feedback Loop Report:**
```json
{
  "framework": {...},
  "identified_loops": [...],
  "assumptions": {...},
  "fl1_analysis": {
    "loop_detected": false,
    "indicators": {
      "diversity_trend": -0.0001,
      "concentration_trend": 0.0001
    }
  }
}
```

## Integration with Main Report

The analysis results are referenced in `MILESTONE4_REPORT.md`. To update the report with actual results:

1. Run all three analyses
2. Open the latest JSON reports
3. Extract key findings
4. Update the report with actual numbers (replacing placeholders like `[Results vary based on actual data]`)

## Continuous Testing

For development, you can set up a simple test loop:

```bash
# Watch for changes and re-run tests
while true; do
  python analysis/test_analyses.py
  sleep 60
done
```

## Next Steps

After testing:

1. **Review Results**: Check the JSON reports for meaningful insights
2. **Update Report**: Update `MILESTONE4_REPORT.md` with actual findings
3. **Validate**: Ensure all requirements from the milestone are met
4. **Document**: Note any issues or limitations in the analysis


