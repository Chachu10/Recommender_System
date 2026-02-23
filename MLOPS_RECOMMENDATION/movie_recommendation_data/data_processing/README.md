# Data Processing

This folder contains the ETL, monitoring, and export components of the movie recommendation pipeline.

---

## 🛠️ Components
- **data_collection_system.py** – Ingests streaming logs (Kafka), movie metadata, and user data
- **data_analysis.py** – Exploratory data analysis and visualization
- **data_monitoring.py** – Real-time checks on data quality and pipeline health
- **data_export.py** – Outputs processed datasets to `data/processed/<timestamp>/`
- **quick_test.py** – Connectivity and pipeline smoke test

---

## 📊 Data Sources
- **Kafka topic**: user watch logs, ratings, recommendation requests  
- **Movie metadata**: API dumps (title, genres, popularity, vote counts)  
- **User metadata**: demographics, history

---

## 🔄 Workflow
1. **Collect raw events** → SQLite `data/collected/movie_data.db`
2. **Enrich with metadata** → Movie/user tables in SQLite
3. **Transform to structured tables** → `data/processed/<timestamp>/`
4. **Monitor**: Missing values, schema drift, duplicates

---

## ▶️ Usage
```bash
python data_collection_system.py   # collect from Kafka
python data_monitoring.py          # validate quality
python data_analysis.py            # run EDA
python quick_test.py               # connectivity test
```

---

## 📦 Outputs
- **Database**: `data/collected/movie_data.db` (SQLite)
- **Processed**: `data/processed/<timestamp>/events.parquet`
- **Logs**: `data_collection.log`

---

## 📋 Notes
- Config in `config.json` (auto-generated if missing)
- SSH tunnel to Kafka broker required (`ssh -L 9092:localhost:9092 kafka-server -N`)
- Data collection runs continuously (Ctrl+C to stop)
