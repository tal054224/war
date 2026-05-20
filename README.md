# FastAPI Server Boilerplate

A modern, robust, and production-ready FastAPI boilerplate structure featuring SQLAlchemy 2.0 (SQLite database out-of-the-box), Pydantic v2 configuration management, CORS setup, and testing setup with `pytest` and `httpx`.

## Project Structure

```
war/
├── README.md
├── requirements.txt
├── .gitignore
├── app/
│   ├── main.py              # Application entry point & setup
│   ├── api/
│   │   ├── deps.py          # API dependency injection helpers (e.g. database session)
│   │   ├── router.py        # Base router linking API versions
│   │   └── v1/
│   │       ├── router.py    # v1 API router mapping specific resources
│   │       └── endpoints/
│   │           ├── health.py  # Service and DB health check endpoint
│   │           └── items.py   # Example CRUD operations endpoints
│   ├── core/
│   │   ├── config.py        # Settings management with pydantic-settings
│   │   └── database.py      # SQLAlchemy engine and session configuration
│   ├── models/
│   │   └── item.py          # Example SQLAlchemy database model
│   └── schemas/
│       └── item.py          # Example Pydantic validation schemas
└── tests/
    ├── conftest.py          # pytest configurations and fixtures (including isolated test DB)
    ├── test_health.py       # Integration tests for health check
    └── test_items.py        # Integration tests for items CRUD
```

## Prerequisites

- Python 3.10+ installed

## Setup Instructions

### 1. Create a Virtual Environment

Initialize a virtual environment in the project directory using `venv`:

```bash
python3 -m venv .venv
```

### 2. Activate the Virtual Environment

- **macOS/Linux**:
  ```bash
  source .venv/bin/activate
  ```
- **Windows (Command Prompt)**:
  ```cmd
  .venv\Scripts\activate.bat
  ```
- **Windows (PowerShell)**:
  ```powershell
  .venv\Scripts\Activate.ps1
  ```

### 3. Install Dependencies

Update `pip` and install project requirements:

```bash
pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Create local environment variables (Optional)

You can customize app configuration by creating a `.env` file in the root directory:

```env
PROJECT_NAME="My Custom API"
DATABASE_URL="sqlite:///./custom.db"
```

## Running the Server

Start the local development server with automatic reload:

```bash
uvicorn app.main:app --reload
```

- **Interactive API Documentation (Swagger UI)**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
- **Alternative Documentation (ReDoc)**: [http://127.0.0.1:8000/redoc](http://127.0.0.1:8000/redoc)

## Running Tests

Run the test suite using `pytest`:

```bash
pytest
```
