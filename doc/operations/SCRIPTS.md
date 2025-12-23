# Operational Scripts

This document details the utility scripts available in `backend/scripts/` for managing and debugging the Airweave environment.

## `bootstrap_obsidian.py`

**Purpose**: Automates the setup of the Airweave environment for Obsidian sync.
**Location**: `backend/scripts/bootstrap_obsidian.py`

### What it does
1.  **Health Check**: Verifies the backend API is reachable.
2.  **Organization**: Checks for an existing Organization or creates a default one.
3.  **Collection**: Checks for an existing Collection (e.g., "Obsidian Vault") or creates one.
4.  **Source Connection**: Checks for an existing Obsidian source connection (using `short_name="obsidian"`). If missing, it creates it using credentials from env vars.

### Usage
```bash
cd backend
source ../.env
poetry run python scripts/bootstrap_obsidian.py
```

## `audit_obsidian_vault.py`

**Purpose**: Debugging tool to audit the Obsidian Local REST API and verify file visibility.
**Location**: `backend/scripts/audit_obsidian_vault.py`

### What it does
1.  Connects to the Obsidian API (handling the `127.0.0.1` requirement).
2.  Recursively lists all files in the vault.
3.  Prints a summary of:
    -   Total file count.
    -   Top 20 largest files (useful for finding "massive document" candidates).
    -   A sample of file paths.

### Usage
```bash
cd backend
source ../.env
poetry run python scripts/audit_obsidian_vault.py
```

## `reset_zombie_jobs.py`

**Purpose**: Forcefully fails stuck sync jobs in the database.
**Location**: `backend/scripts/reset_zombie_jobs.py`

### What it does
1.  Connects directly to the PostgreSQL database.
2.  Finds `sync_job` records with status `pending` or `in_progress`.
3.  Updates their status to `failed` to release the lock on the sync process.

### Usage
Reset a specific job:
```bash
poetry run python scripts/reset_zombie_jobs.py <JOB_ID>
```

Reset ALL running jobs (Use with caution):
```bash
poetry run python scripts/reset_zombie_jobs.py --all
```
