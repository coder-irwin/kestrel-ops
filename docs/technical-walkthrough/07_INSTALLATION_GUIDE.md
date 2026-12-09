# 07 — Step-by-Step Installation Guide

Follow these steps to install the complete workspace on a fresh machine.

---

## Step 1: Install System Prerequisites

- **Python 3.11+** (`python3 --version`)
- **Git** (`git --version`)
- *(Recommended)* **Google Chrome** installed locally if operators wish to select `Official Google Chrome` alongside bundled Playwright Chromium.

---

## Step 2: Clone & Enter Repository

```bash
git clone <your-repository-url> kestrel_work
cd kestrel_work
```

---

## Step 3: Create Virtual Environment & Install Dependencies

### macOS & Linux
```bash
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
```

### Windows (PowerShell or CMD)
```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\pip.exe install -r requirements.txt
```

**Expected Installed Key Packages (Verified)**:
- `Flask==3.1.3`
- `playwright==1.64.1` (or newer matching `>=1.64.0`)
- `pandas==3.1.1`, `openpyxl==3.1.5`
- `python-dotenv==1.2.4`, `requests==2.34.2`

---

## Step 4: Install Playwright Browser Binaries

Playwright requires its Chromium browser runtime (plus Linux system libraries on Ubuntu/Debian servers):

```bash
# macOS / Windows
.venv/bin/python -m playwright install chromium

# Linux (add --with-deps for headless shared libs)
.venv/bin/python -m playwright install chromium --with-deps
```

---

## Step 5: Configure Environment Secrets

```bash
cp .env.example .env
# Edit .env with your DataImpulse credentials (PROXY_SERVER, PROXY_USER, PROXY_PASS)
# and optional MXroute / SMSPool / YouTube campaign defaults.
```

Ensure launcher scripts have execute permissions on macOS/Linux:
```bash
chmod +x unified_suite/start_unified.sh unified_suite/START_UNIFIED_MAC.command
```

---

## Step 6: Verify Installation Before Launch

```bash
# 1. Syntax & import verification
.venv/bin/python -m py_compile unified_suite/*.py unified_suite/adapters/*.py unified_suite/tests/*.py

# 2. Run automated unit & API contract tests
.venv/bin/python -m unittest discover -s unified_suite/tests -v
```

**Expected Output**: `Ran 8 tests ... OK` (exit code `0`).
