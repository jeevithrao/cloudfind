"""
Notification Service - In-App Notifications & Automatic Match Detection
"""

from fastapi import FastAPI, HTTPException, Depends, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict
from jose import JWTError, jwt
from datetime import datetime
from typing import Optional, List
from dotenv import load_dotenv
from sqlalchemy.orm import Session
from sqlalchemy import and_, desc, func
import logging
import os
from contextlib import asynccontextmanager

from shared_db.models import Notification, User, Item
from shared_db.config import init_db, get_db, SessionLocal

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

app = FastAPI(lifespan=lifespan, title="Notification Service", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

JWT_SECRET = os.getenv("JWT_SECRET", "fallback_secret_change_me")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")

bearer = HTTPBearer()

# ── Pydantic Models ────────────────────────────────────────────────────────

class NotificationResponse(BaseModel):
    id: str
    user_id: str
    item_id: Optional[str] = None
    message: str
    read: bool
    created_at: str

    model_config = ConfigDict(from_attributes=True)

    @classmethod
    def model_validate(cls, obj, **kwargs):
        if hasattr(obj, '_sa_instance_state'):
            return cls(
                id=obj.id,
                user_id=obj.user_id,
                item_id=obj.item_id,
                message=obj.message,
                read=obj.read,
                created_at=obj.created_at.isoformat() if obj.created_at else '',
            )
        return super().model_validate(obj, **kwargs)

class NotificationListResponse(BaseModel):
    notifications: List[NotificationResponse]
    unread_count: int
    total_count: int

class PushNotificationRequest(BaseModel):
    user_id: str
    message: str
    item_id: Optional[str] = None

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

def create_notification(user_id: str, message: str, item_id: Optional[str] = None, db: Session = None):
    """Create a notification. If no db session provided, creates and closes its own."""
    should_close = db is None
    if should_close:
        db = SessionLocal()
    try:
        notif = Notification(user_id=user_id, message=message, item_id=item_id, read=False)
        db.add(notif)
        db.commit()
        db.refresh(notif)
        return notif
    finally:
        if should_close:
            db.close()

# ── Routes ─────────────────────────────────────────────────────────────────



@app.get("/notify/health")
def health():
    return {"status": "ok", "service": "notifications"}

@app.get("/notify/me", response_model=NotificationListResponse)
def get_my_notifications(
    page: int = Query(1, ge=1),
    per_page: int = Query(20, ge=5, le=100),
    unread_only: bool = False,
    user_id: str = Depends(verify_token),
    db: Session = Depends(get_db)
):
    get_user_or_404(user_id, db)
    query = db.query(Notification).filter(Notification.user_id == user_id)
    if unread_only:
        query = query.filter(Notification.read == False)

    total = query.count()
    unread_count = db.query(Notification).filter(
        and_(Notification.user_id == user_id, Notification.read == False)
    ).count()

    notifications = query.order_by(desc(Notification.created_at)).offset(
        (page - 1) * per_page
    ).limit(per_page).all()

    return NotificationListResponse(
        notifications=[NotificationResponse.model_validate(n) for n in notifications],
        unread_count=unread_count,
        total_count=total
    )

@app.get("/notify/unread-count")
def get_unread_count(user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    get_user_or_404(user_id, db)
    unread = db.query(Notification).filter(
        and_(Notification.user_id == user_id, Notification.read == False)
    ).count()
    return {"unread_count": unread}

# Fixed route: was /notify/{notif_id}/read, frontend called /notify/read/{id}
# Keeping BOTH so either works
@app.put("/notify/read/{notif_id}")
def mark_notification_read_v2(notif_id: str, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    return _mark_read(notif_id, user_id, db)

@app.put("/notify/{notif_id}/read")
def mark_notification_read(notif_id: str, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    return _mark_read(notif_id, user_id, db)

def _mark_read(notif_id: str, user_id: str, db: Session):
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notif.user_id != user_id:
        raise HTTPException(status_code=403, detail="Not your notification")
    notif.read = True
    db.commit()
    db.refresh(notif)
    return NotificationResponse.model_validate(notif)

@app.put("/notify/read-all")
def mark_all_read(user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    get_user_or_404(user_id, db)
    updated = db.query(Notification).filter(
        and_(Notification.user_id == user_id, Notification.read == False)
    ).update({"read": True}, synchronize_session=False)
    db.commit()
    logger.info(f"Marked {updated} notifications as read for {user_id}")
    return {"message": "All notifications marked as read", "count": updated}

@app.delete("/notify/{notif_id}")
def delete_notification(notif_id: str, user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    notif = db.query(Notification).filter(Notification.id == notif_id).first()
    if not notif:
        raise HTTPException(status_code=404, detail="Notification not found")
    if notif.user_id != user_id:
        raise HTTPException(status_code=403, detail="Not your notification")
    db.delete(notif)
    db.commit()
    return {"message": "Notification deleted"}

@app.post("/notify/push")
def push_notification(req: PushNotificationRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.id == req.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    notif = create_notification(user_id=req.user_id, message=req.message, item_id=req.item_id, db=db)
    logger.info(f"Notification pushed to user {req.user_id}")
    return NotificationResponse.model_validate(notif)

@app.post("/notify/check-matches")
async def check_and_notify_matches(item_id: str, owner_id: str, db: Session = Depends(get_db)):
    try:
        source = db.query(Item).filter(Item.id == item_id).first()
        if not source:
            return {"message": "Item not found", "matched": 0}

        looking_for = "found" if source.status == "lost" else "lost"
        candidates = db.query(Item).filter(
            and_(Item.status == looking_for, Item.user_id != owner_id, Item.deleted_at == None)
        ).all()

        source_words = set((source.title + " " + source.description).lower().split())
        matched_count = 0

        for candidate in candidates:
            candidate_words = set((candidate.title + " " + candidate.description).lower().split())
            word_overlap = len(source_words & candidate_words)
            category_match = source.category == candidate.category
            if category_match or word_overlap >= 2:
                message = (
                    f"📍 A {looking_for} item matching '{source.title}' "
                    f"was posted in {source.location}!"
                )
                create_notification(user_id=candidate.user_id, message=message, item_id=source.id, db=db)
                matched_count += 1

        return {"message": f"Notified {matched_count} users", "matched": matched_count}
    except Exception as e:
        logger.error(f"Error checking matches for item {item_id}: {str(e)}")
        return {"message": "Error checking matches", "matched": 0}

@app.get("/notify/stats")
def get_notification_stats(user_id: str = Depends(verify_token), db: Session = Depends(get_db)):
    get_user_or_404(user_id, db)
    total = db.query(Notification).filter(Notification.user_id == user_id).count()
    unread = db.query(Notification).filter(
        and_(Notification.user_id == user_id, Notification.read == False)
    ).count()
    return {
        "unread_count": unread,
        "total_count": total,
        "read_count": total - unread,
        "percentage_unread": round((unread / total * 100) if total > 0 else 0, 2)
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8004)
