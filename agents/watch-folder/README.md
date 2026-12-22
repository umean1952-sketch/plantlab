# PlantLab Watch Folder Instrument Daemon

Lightweight local watcher for laboratory PCs connected to **Bio-Rad**, **Thermo Fisher**, **Agilent**, and domestic instruments (qPCR, NanoDrop / UV-Vis, plate readers, HPLC/GC/MS CSV/XML exports, gel imagers).

Every exported file is normalized into the simplified Allotrope Simple Model (ASM)-inspired JSON contract (`plantlab.asm.v1`) and pushed to `POST /api/watch/ingest`. Unsupported binary formats (TIFF gel images, PDFs, proprietary vendor files) are recorded honestly as a `raw_manifest` (filename, byte size, SHA-256, MIME type, timestamp) without fabricating measurements.

## Supported Parsers

| Parser | Instruments / Formats | Extracted Fields |
| --- | --- | --- |
| `biorad_cfx_qpcr` | Bio-Rad CFX96 / CFX384 CSV exports | `well`, `sample`, `target`, `fluor`, `cq`, `cq_mean`, per-group Cq summary |
| `plate_reader_uvvis` | Thermo NanoDrop TSV/CSV, UV-Vis / microplate readers | `sample`, `wavelength_nm`, `absorbance`, `concentration`, `a260`, `a280`, `a260_280`, `a260_230` |
| `agilent_thermo_generic` | Agilent ChemStation/OpenLab & Thermo Chromeleon/Xcalibur CSV or XML summaries | Structured table rows + header/XML metadata key-values |
| `raw_manifest` | Gel TIFF/PNG, PDF reports, proprietary files | `filename`, `byte_size`, `sha256`, `mime_type`, `detected_at` (`measurements: []`) |

## Quickstart (Windows Lab PC)

```powershell
cd agents\watch-folder
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# One-shot scan of existing exports
python watcher.py --watch-dir "D:\BioRad_Exports" --api-url "http://192.168.1.50:8000" --instrument "Bio-Rad CFX96" --once

# Continuous watch mode (keeps dedupe state in .plantlab-watch-state.json)
python watcher.py --watch-dir "D:\BioRad_Exports" --api-url "http://192.168.1.50:8000" --instrument "Bio-Rad CFX96"
```

## Quickstart (macOS / Linux)

```bash
cd agents/watch-folder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# One-shot scan and attach to a specific experiment run
python3 watcher.py \
  --watch-dir "$HOME/InstrumentExports" \
  --api-url "http://localhost:8000" \
  --instrument "Thermo NanoDrop One" \
  --run-id "<experiment_run_id>" \
  --once

# Continuous watch mode (multi-user mode requires --token)
python3 watcher.py \
  --watch-dir "$HOME/InstrumentExports" \
  --api-url "http://localhost:8000" \
  --token "$PLANTLAB_TOKEN" \
  --instrument "Agilent HPLC"
```

## Deduplication

Processed file SHA-256 digests are persisted to `<watch-dir>/.plantlab-watch-state.json` (override with `--state-file`). Restarting the daemon will never re-upload unchanged files, while newly modified files with a new SHA-256 are ingested automatically.
