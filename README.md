# Food delivery backend (M1 + M2 scaffold)

Needs Python 3.10+ and PostgreSQL.

    python -m venv .venv && source .venv/bin/activate    # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    export DATABASE_URL=postgresql://user:pass@localhost:5432/food
    export JWT_SECRET=<at least 32 random characters>
    export ADMIN_PASSWORD=<choose one>
    python seed.py                 # run once
    uvicorn app.main:app --reload  # API docs at /docs
    python -m pytest               # use a throwaway database

PowerShell: `$env:JWT_SECRET="..."` instead of `export`.

Read in this order: schema.sql, app/auth.py, app/orders.py, tests/test_flow.py.
