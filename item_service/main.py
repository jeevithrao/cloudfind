"""
Item Service - Lost & Found Item Management
"""

from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, field_validator, ConfigDict
from jose import JWTError, jwt
from datetime import datetime
from typing import Optional, List
from dotenv import load_dotenv
from sqlalchemy.orm import Session
from sqlalchemy import desc, and_
import logging
import os
from contextlib import asynccontextmanager

from shared_db.models import User, Item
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

app = FastAPI(lifespan=lifespan, title="Item Service", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

JWT_SECRET = os.getenv("JWT_SECRET", "fallback_secret_change_me")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

VALID_CATEGORIES = [
    "wallet", "phone", "keys", "id_card",
    "bag", "laptop", "tablet", "watch",
    "jewelry", "documents", "umbrella", "other"
]
VALID_STATUSES = ["lost", "found", "claimed"]

bearer = HTTPBearer()

# ── Pydantic Models ────────────────────────────────────────────────────────

class ItemRequest(BaseModel):
    title: str
    description: str
    category: str
    location: str
    date: str

    @field_validator('title')
    @classmethod
    def validate_title(cls, v):
        if not v or len(v.strip()) < 3:
            raise ValueError('Title must be at least 3 characters')
        if len(v) > 200:
            raise ValueError('Title must be less than 200 characters')
        return v.strip()

    @field_validator('description')
    @classmethod
    def validate_description(cls, v):
        if not v or len(v.strip()) < 10:
            raise ValueError('Description must be at least 10 characters')
        if len(v) > 5000:
            raise ValueError('Description must be less than 5000 characters')
        return v.strip()

    @field_validator('category')
    @classmethod
    def validate_category(cls, v):
        if v not in VALID_CATEGORIES:
            raise ValueError(f'Category must be one of: {", ".join(VALID_CATEGORIES)}')
        return v

    @field_validator('location')
    @classmethod
    def validate_location(cls, v):
        if not v or len(v.strip()) < 3:
            raise ValueError('Location must be at least 3 characters')
        if len(v) > 255:
            raise ValueError('Location must be less than 255 characters')
        return v.strip()

    @field_validator('date')
    @classmethod
    def validate_date(cls, v):
        try:
            datetime.strptime(v, '%Y-%m-%d')
        except ValueError:
            raise ValueError('Date must be in YYYY-MM-DD format')
        return v

class UpdateItemRequest(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    location: Optional[str] = None
    date: Optional[str] = None
    status: Optional[str] = None

    @field_validator('category')
    @classmethod
    def validate_category(cls, v):
        if v is not None and v not in VALID_CATEGORIES:
            raise ValueError(f'Category must be one of: {", ".join(VALID_CATEGORIES)}')
        return v

    @field_validator('status')
    @classmethod
    def validate_status(cls, v):
        if v is not None and v not in VALID_STATUSES:
            raise ValueError(f'Status must be one of: {", ".join(VALID_STATUSES)}')
        return v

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

class ItemListResponse(BaseModel):
    items: List[ItemResponse]
    count: int
    total: int
    page: int
    per_page: int
    total_pages: int

class CategoryListResponse(BaseModel):
    categories: List[str]

# ── Auth helpers ───────────────────────────────────────────────────────────

def verify_token(credentials: HTTPAuthorizationCredentials = Depends(bearer)) -> str:
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="Invalid token")
        return user_id
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")

def get_user_or_404(user_id: str, db: Session) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user

def get_item_or_404(item_id: str, db: Session) -> Item:
    item = db.query(Item).filter(and_(Item.id == item_id, Item.deleted_at == None)).first()
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    return item

def check_ownership(item: Item, user_id: str):
    if item.user_id != user_id:
        raise HTTPException(status_code=403, detail="You don't have permission to modify this item")

# ── Routes ─────────────────────────────────────────────────────────────────



@app.get("/items/health")
def health():
    return {"status": "ok", "service": "items"}

@app.get("/items/categories", response_model=CategoryListResponse)
def get_categories():
    return CategoryListResponse(categories=VALID_CATEGORIES)

@app.get("/items/list", response_model=ItemListResponse)
def list_items(
    status: Optional[str] = None,
    category: Optional[str] = None,
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=5, le=100),
    db: Session = Depends(get_db)
):
    query = db.query(Item).filter(Item.deleted_at == None)
    if status:
        if status not in VALID_STATUSES:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
        query = query.filter(Item.status == status)
    if category:
        if category not in VALID_CATEGORIES:
            raise HTTPException(status_code=400, detail=f"Invalid category: {category}")
        query = query.filter(Item.category == category)
    total = query.count()
    items = query.order_by(desc(Item.created_at)).offset((page - 1) * per_page).limit(per_page).all()
    total_pages = (total + per_page - 1) // per_page
    return ItemListResponse(
        items=[ItemResponse.model_validate(i) for i in items],
        count=len(items),
        total=total,
        page=page,
        per_page=per_page,
        total_pages=total_pages
    )

@app.get("/items/my", response_model=ItemListResponse)
def my_items(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=5, le=100),
    user_id: str = Depends(verify_token),
    db: Session = Depends(get_db)
):
    query = db.query(Item).filter(and_(Item.user_id == user_id, Item.deleted_at == None))
    total = query.count()
    items = query.order_by(desc(Item.created_at)).offset((page - 1) * per_page).limit(per_page).all()
    total_pages = (total + per_page - 1) // per_page
    return ItemListResponse(
        items=[ItemResponse.model_validate(i) for i in items],
        count=len(items),
        total=total,
        page=page,
        per_page=per_page,
        total_pages=total_pages
    )

@app.get("/items/{item_id}", response_model=ItemResponse)
def get_item(item_id: str, db: Session = Depends(get_db)):
    return ItemResponse.model_validate(get_item_or_404(item_id, db))

@app.post("/items/lost", response_model=ItemResponse)
def post_lost_item(req: ItemRequest, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    get_user_or_404(user_id, db)
    item = Item(user_id=user_id, title=req.title, description=req.description,
                category=req.category, location=req.location, date=req.date, status="lost")
    db.add(item)
    db.commit()
    db.refresh(item)
    logger.info(f"Lost item created: {item.id} by {user_id}")
    return ItemResponse.model_validate(item)

@app.post("/items/found", response_model=ItemResponse)
def post_found_item(req: ItemRequest, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    get_user_or_404(user_id, db)
    item = Item(user_id=user_id, title=req.title, description=req.description,
                category=req.category, location=req.location, date=req.date, status="found")
    db.add(item)
    db.commit()
    db.refresh(item)
    logger.info(f"Found item created: {item.id} by {user_id}")
    return ItemResponse.model_validate(item)

@app.put("/items/{item_id}", response_model=ItemResponse)
def update_item(item_id: str, req: UpdateItemRequest, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    item = get_item_or_404(item_id, db)
    check_ownership(item, user_id)
    for key, value in req.model_dump(exclude_unset=True).items():
        if value is not None:
            setattr(item, key, value)
    item.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(item)
    logger.info(f"Item updated: {item_id} by {user_id}")
    return ItemResponse.model_validate(item)

@app.delete("/items/{item_id}")
def delete_item(item_id: str, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    item = get_item_or_404(item_id, db)
    check_ownership(item, user_id)
    item.deleted_at = datetime.utcnow()
    db.commit()
    logger.info(f"Item deleted: {item_id} by {user_id}")
    return {"message": "Item deleted successfully"}

@app.put("/items/{item_id}/claim", response_model=ItemResponse)
def claim_item(item_id: str, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    item = get_item_or_404(item_id, db)
    if item.status == "claimed":
        raise HTTPException(status_code=400, detail="Item already claimed")
    item.status = "claimed"
    item.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(item)
    logger.info(f"Item claimed: {item_id} by {user_id}")
    return ItemResponse.model_validate(item)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
