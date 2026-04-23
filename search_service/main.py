"""
Search Service - Item Search & Matching
"""

from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict
from typing import Optional, List
from datetime import datetime
from dotenv import load_dotenv
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, or_
import logging
import os
from contextlib import asynccontextmanager
import warnings
warnings.filterwarnings("ignore", message=".*fuzzywuzzy.*")
from fuzzywuzzy import fuzz

from shared_db.models import Item
from shared_db.config import init_db, get_db

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_db()
        logger.info("Database initialized")
    except Exception as e:
        logger.error(f"Failed to initialize database: {str(e)}")
    yield

app = FastAPI(lifespan=lifespan, title="Search Service", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

VALID_CATEGORIES = [
    "wallet", "phone", "keys", "id_card",
    "bag", "laptop", "tablet", "watch",
    "jewelry", "documents", "umbrella", "other"
]

FUZZY_MATCH_THRESHOLD = 70
DATE_RANGE_DAYS = 7
CATEGORY_WEIGHT = 30
FUZZY_WEIGHT = 40
LOCATION_WEIGHT = 20
DATE_WEIGHT = 10

# ── Pydantic Models ────────────────────────────────────────────────────────

class ItemResponse(BaseModel):
    id: str
    user_id: str
    title: str
    description: str
    category: str
    location: str
    date: str
    status: str
    image_url: Optional[str] = None
    created_at: str
    updated_at: str

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def model_validate(cls, obj, **kwargs):
        if hasattr(obj, '_sa_instance_state'):
            return cls(
                id=obj.id,
                user_id=obj.user_id,
                title=obj.title,
                description=obj.description,
                category=obj.category,
                location=obj.location,
                date=obj.date,
                status=obj.status,
                image_url=obj.image_url,
                created_at=obj.created_at.isoformat() if obj.created_at else '',
                updated_at=obj.updated_at.isoformat() if obj.updated_at else '',
            )
        return super().model_validate(obj, **kwargs)

class SearchResultsResponse(BaseModel):
    results: List[ItemResponse]
    count: int
    query: Optional[str] = None

class MatchResponse(BaseModel):
    item: ItemResponse
    matches: List[ItemResponse]
    count: int
    match_details: Optional[List[dict]] = None

# ── Matching Algorithm ─────────────────────────────────────────────────────

def calculate_fuzzy_score(text1: str, text2: str) -> int:
    words1 = text1.lower().split()
    words2 = text2.lower().split()
    max_score = 0
    for w1 in words1:
        for w2 in words2:
            max_score = max(max_score, fuzz.ratio(w1, w2))
    return max_score

def calculate_date_proximity(date1_str: str, date2_str: str) -> int:
    try:
        date1 = datetime.strptime(date1_str, '%Y-%m-%d').date()
        date2 = datetime.strptime(date2_str, '%Y-%m-%d').date()
        days_diff = abs((date1 - date2).days)
        if days_diff == 0:
            return 100
        if days_diff <= DATE_RANGE_DAYS:
            return max(0, 100 - (days_diff * 15))
        return 0
    except Exception:
        return 0

def calculate_location_similarity(loc1: str, loc2: str) -> int:
    if loc1.lower() == loc2.lower():
        return 100
    if loc1.lower() in loc2.lower() or loc2.lower() in loc1.lower():
        return 70
    fuzzy = fuzz.token_set_ratio(loc1.lower(), loc2.lower())
    return fuzzy if fuzzy > 40 else 0

def score_match(source: Item, candidate: Item) -> int:
    score = 0
    if source.category == candidate.category:
        score += CATEGORY_WEIGHT
    source_text = f"{source.title} {source.description}"
    candidate_text = f"{candidate.title} {candidate.description}"
    fuzzy_score = calculate_fuzzy_score(source_text, candidate_text)
    if fuzzy_score >= FUZZY_MATCH_THRESHOLD:
        score += int((fuzzy_score - FUZZY_MATCH_THRESHOLD) / (100 - FUZZY_MATCH_THRESHOLD) * FUZZY_WEIGHT)
    location_score = calculate_location_similarity(source.location, candidate.location)
    score += int((location_score / 100) * LOCATION_WEIGHT)
    date_score = calculate_date_proximity(source.date, candidate.date)
    score += int((date_score / 100) * DATE_WEIGHT)
    return min(100, max(0, score))

# ── Routes ─────────────────────────────────────────────────────────────────



@app.get("/search/health")
def health():
    return {"status": "ok", "service": "search"}

@app.get("/search", response_model=SearchResultsResponse)
def search(
    q: Optional[str] = None,
    category: Optional[str] = None,
    location: Optional[str] = None,
    status: Optional[str] = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=5, le=100),
    db: Session = Depends(get_db)
):
    query = db.query(Item).filter(and_(Item.deleted_at == None, Item.status != "claimed"))

    if q:
        query = query.filter(or_(Item.title.ilike(f"%{q}%"), Item.description.ilike(f"%{q}%")))
    if category:
        if category not in VALID_CATEGORIES:
            raise HTTPException(status_code=400, detail=f"Invalid category: {category}")
        query = query.filter(Item.category == category)
    if location:
        query = query.filter(Item.location.ilike(f"%{location}%"))
    if status:
        if status not in ["lost", "found"]:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
        query = query.filter(Item.status == status)

    total = query.count()
    items = query.order_by(desc(Item.created_at)).offset((page - 1) * per_page).limit(per_page).all()

    logger.info(f"Search: q={q}, category={category}, location={location} → {len(items)} results")
    return SearchResultsResponse(
        results=[ItemResponse.model_validate(i) for i in items],
        count=len(items),
        query=q
    )

@app.get("/search/match/{item_id}", response_model=MatchResponse)
def find_matches(
    item_id: str,
    limit: int = Query(5, ge=1, le=20),
    min_score: int = Query(30, ge=0, le=100),
    db: Session = Depends(get_db)
):
    source = db.query(Item).filter(Item.id == item_id).first()
    if not source:
        raise HTTPException(status_code=404, detail="Item not found")

    looking_for = "found" if source.status == "lost" else "lost"
    candidates = db.query(Item).filter(
        and_(Item.status == looking_for, Item.deleted_at == None, Item.id != item_id)
    ).all()

    scored = [(score_match(source, c), c) for c in candidates]
    scored = [(s, c) for s, c in scored if s >= min_score]
    scored.sort(key=lambda x: x[0], reverse=True)
    top = scored[:limit]

    match_details = [
        {
            "matched_item_id": item.id,
            "score": score,
            "category_match": source.category == item.category,
            "fuzzy_score": calculate_fuzzy_score(
                f"{source.title} {source.description}",
                f"{item.title} {item.description}"
            ),
            "location_match": calculate_location_similarity(source.location, item.location) >= 70,
            "date_match": calculate_date_proximity(source.date, item.date) >= 50
        }
        for score, item in top
    ]

    logger.info(f"Found {len(top)} matches for item {item_id}")
    return MatchResponse(
        item=ItemResponse.model_validate(source),
        matches=[ItemResponse.model_validate(i) for _, i in top],
        count=len(top),
        match_details=match_details
    )

@app.get("/search/advanced")
def advanced_search(
    category: Optional[str] = None,
    location: Optional[str] = None,
    status: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    sort_by: str = Query("newest", pattern="^(newest|oldest)$"),
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=5, le=100),
    db: Session = Depends(get_db)
):
    query = db.query(Item).filter(and_(Item.deleted_at == None, Item.status != "claimed"))

    if category:
        if category not in VALID_CATEGORIES:
            raise HTTPException(status_code=400, detail=f"Invalid category: {category}")
        query = query.filter(Item.category == category)
    if location:
        query = query.filter(Item.location.ilike(f"%{location}%"))
    if status:
        if status not in ["lost", "found"]:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
        query = query.filter(Item.status == status)
    if date_from:
        try:
            datetime.strptime(date_from, '%Y-%m-%d')
            query = query.filter(Item.date >= date_from)
        except ValueError:
            raise HTTPException(status_code=400, detail="date_from must be YYYY-MM-DD")
    if date_to:
        try:
            datetime.strptime(date_to, '%Y-%m-%d')
            query = query.filter(Item.date <= date_to)
        except ValueError:
            raise HTTPException(status_code=400, detail="date_to must be YYYY-MM-DD")

    query = query.order_by(Item.created_at if sort_by == "oldest" else desc(Item.created_at))
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    total_pages = (total + per_page - 1) // per_page

    return {
        "results": [ItemResponse.model_validate(i) for i in items],
        "count": len(items),
        "total": total,
        "page": page,
        "per_page": per_page,
        "total_pages": total_pages,
        "filters": {"category": category, "location": location, "status": status, "date_from": date_from, "date_to": date_to}
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8003)
