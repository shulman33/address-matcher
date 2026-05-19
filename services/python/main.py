import os

import uvicorn
from fastapi import FastAPI, HTTPException

from matcher import match_query
from models import MatchRequest, MatchResponse

app = FastAPI(title="address-matcher (python)")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/match", response_model=MatchResponse)
def match(req: MatchRequest) -> MatchResponse:
    if not req.candidates:
        raise HTTPException(status_code=400, detail="candidates must be non-empty")
    return match_query(req.query, req.candidates)


def main() -> None:
    port = int(os.environ.get("PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")


if __name__ == "__main__":
    main()
