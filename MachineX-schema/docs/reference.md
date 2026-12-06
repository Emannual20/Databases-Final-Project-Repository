# References

## Part 2: Predictive maintenance data

For Part 2, I used Microsoft's public **Predictive Maintenance** sample dataset. The project downloads the five CSV files from Microsoft's Azure sample files location when available, with a public GitHub mirror as a fallback. `data/download.py` verifies each downloaded file with its recorded SHA-256 checksum.

- [Microsoft Azure sample files](https://azuremlsampleexperiments.blob.core.windows.net/datasets/) — original download location used by the project.
- [Microsoft Azure Predictive Maintenance dataset on Kaggle](https://www.kaggle.com/datasets/arnabbiswas1/microsoft-azure-predictive-maintenance) — dataset listing and overview.
- [GitHub mirror used as download fallback](https://github.com/ashishpatel26/Predictive_Maintenance_using_Machine-Learning_Microsoft_Casestudy/tree/master/data) — alternate location for the source CSV files.

### Dataset summary

The dataset is **simulated** and intended for predictive-maintenance examples; it does not represent live measurements from RICE & SHINE. It contains five related CSV files: machine metadata for 100 machines, hourly telemetry readings (voltage, rotation, pressure and vibration) across 2015, non-fatal error events, maintenance records and component failure events. The project retains the original timestamps and uses the selected source machine, ID 17, for its operational database. The RICE & SHINE plant and machine naming are the project's story mapping, not fields supplied by the source dataset.

See the project's [data contract](data-contract.md) for field definitions, row handling and mapping details, and [`data/download.py`](../data/download.py) for retrieval URLs and checksums.
