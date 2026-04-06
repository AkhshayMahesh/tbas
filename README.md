# TBAS (Tally Bill Automation System) - v1

## Backend (FastAPI)

- Review queue: `GET /api/v1/bills` (optional `?status=EXTRACTED,NEEDS_RESOLUTION,RESOLVED`)
- Skip bill: `POST /api/v1/bills/{id}/skip` with JSON body `{ "reason": "..." }` (optional)

1. Copy `.env.example` to `.env`
2. Install Python deps: `pip install -r requirements.txt`
3. Initialize DB: `python -c "from backend.database import init_db; init_db()"`
`cd /home/am/shop/tbas && . .venv/bin/activate`
4. Run: `uvicorn backend.main:app --host 127.0.0.1 --port 8000`

## Frontend (React)

1. `cd frontend`
2. Install: `npm install`
3. Run dev server: `npm run dev`

## Notes

OCR/LLM provider calls require API keys and additional system packages (Tesseract + Poppler on Windows).

