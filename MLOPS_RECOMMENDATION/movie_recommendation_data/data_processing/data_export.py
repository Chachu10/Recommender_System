#!/usr/bin/env python3
# ONLY RUN THIS IF YOU CTRL+C DURING DATA COLLECTION
from data_collection_system import DataCollectionSystem

collector = DataCollectionSystem()
collector.config["ssh_tunnel"]["enabled"] = False  # prevent tunnel

print("Exporting datasets from existing database...")
collector.export_datasets()
print("Export complete!")
