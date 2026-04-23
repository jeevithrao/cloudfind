#!/usr/bin/env python3
"""
init_db.py - Initialize the database with tables and seed data.
Run once after first startup: python init_db.py
"""

import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from shared_db.config import init_db, SessionLocal
from shared_db.models import User, Item
from passlib.context import CryptContext
import logging

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

def seed_data():
    db = SessionLocal()
    if db.query(User).count() > 0:
        logger.info("Database already seeded, skipping...")
        db.close()
        return

    logger.info("Seeding sample data...")
    try:
        user = User(
            name="John Doe",
            email="john@example.com",
            password_hash=pwd_ctx.hash("Password1")
        )
        db.add(user)
        db.commit()
        logger.info("Created user: john@example.com / Password1")

        items = [
            Item(user_id=user.id, title="Blue Wallet", description="Navy blue leather wallet with gold initials JD. Lost at library entrance. Contains ID and credit cards.", category="wallet", location="Library Building, Room 201", date="2024-04-10", status="lost"),
            Item(user_id=user.id, title="iPhone 14 Pro", description="Space gray iPhone 14 Pro in black case. Has slight dent on the corner. Found near the cafeteria.", category="phone", location="Cafeteria, Main Campus", date="2024-04-09", status="found"),
            Item(user_id=user.id, title="Silver Watch", description="Silver sports watch with blue band. Brand is Timex. Last seen in gym locker room.", category="watch", location="Gym, Locker Room B", date="2024-04-08", status="lost"),
        ]
        db.add_all(items)
        db.commit()
        logger.info(f"Created {len(items)} sample items")
    except Exception as e:
        db.rollback()
        logger.error(f"Error seeding data: {str(e)}")
        raise
    finally:
        db.close()

def main():
    print("\n" + "="*60)
    print("CloudFind Database Initialization")
    print("="*60 + "\n")
    try:
        logger.info("Initializing database schema...")
        init_db()
        logger.info("Adding sample data...")
        seed_data()
        print("\n" + "="*60)
        print("Database initialization complete!")
        print("="*60)
        print("\nTest credentials:")
        print("  Email:    john@example.com")
        print("  Password: Password1")
        print("\nNext: docker compose up --build")
        print("="*60 + "\n")
        return 0
    except Exception as e:
        logger.error(f"Initialization failed: {str(e)}")
        return 1

if __name__ == "__main__":
    sys.exit(main())
