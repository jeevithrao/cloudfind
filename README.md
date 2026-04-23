# CloudFind — Lost & Found Portal

A microservices-based lost & found application for campus communities.

## Architecture

```
nginx (port 80)
├── /auth/     → auth_service      (port 8001) — JWT auth, registration, login
├── /items/    → item_service      (port 8002) — CRUD for lost/found items
├── /search/   → search_service    (port 8003) — fuzzy search & item matching
├── /notify/   → notification_service (port 8004) — in-app notifications
└── /          → frontend          (static HTML/CSS/JS)

MySQL 8.0 (port 3307 externally) — shared database
```

## Prerequisites

- [Docker Desktop](https://www.docker.com/products/docker-desktop/) (includes Docker Compose)
- Ports **80** and **3307** must be free on your machine

---

## Quick Start

### 1. Copy environment file and set a secret

```bash
cp .env.example .env
```

Edit `.env` and replace the `JWT_SECRET` with a fresh random value:

```bash
# Generate a secure secret (run this and paste the output into .env)
python3 -c "import secrets; print(secrets.token_hex(32))"
```

### 2. Build and start all services

```bash
docker compose up --build -d
```

### 3. Wait for MySQL to be ready (~30 seconds), then initialise the database

```bash
docker compose exec auth_service python init_db.py
```

This creates the tables and a sample user:
- **Email:** `john@example.com`
- **Password:** `Password1`

### 4. Open the app

Visit **http://localhost** in your browser.

---

## Verify Everything Is Running

```bash
# Check all containers are up
docker compose ps

# Test health endpoints
curl http://localhost/auth/health
curl http://localhost/items/health
curl http://localhost/search/health
curl http://localhost/notify/health
```

All should return `{"status":"ok",...}`.

---

## Common Commands

```bash
# View live logs
docker compose logs -f

# Logs for a single service
docker compose logs -f auth_service

# Stop everything
docker compose down

# Stop and delete database volume (full reset)
docker compose down -v

# Rebuild after code changes
docker compose up --build -d
```

---

## API Reference

### Auth — `/auth`
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | `/auth/register` | No | Register `{name, email, password}` |
| POST | `/auth/login` | No | Login `{email, password}` → token |
| GET | `/auth/me` | Yes | Get current user |
| POST | `/auth/verify` | Yes | Verify token validity |

### Items — `/items`
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/items/list` | No | List items (`?status=lost&category=phone&page=1&per_page=20`) |
| GET | `/items/my` | Yes | My items |
| GET | `/items/{id}` | No | Get item by ID |
| POST | `/items/lost` | Yes | Report lost item |
| POST | `/items/found` | Yes | Report found item |
| PUT | `/items/{id}` | Yes | Update item (owner only) |
| DELETE | `/items/{id}` | Yes | Soft-delete item (owner only) |
| PUT | `/items/{id}/claim` | Yes | Mark item as claimed |

### Search — `/search`
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/search` | No | Search (`?q=wallet&category=wallet&location=library&status=lost`) |
| GET | `/search/match/{id}` | No | Find fuzzy matches for an item |
| GET | `/search/advanced` | No | Advanced search with date range + sorting |

### Notifications — `/notify`
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| GET | `/notify/me` | Yes | Get my notifications |
| GET | `/notify/unread-count` | Yes | Unread count |
| PUT | `/notify/read/{id}` | Yes | Mark one notification read |
| PUT | `/notify/read-all` | Yes | Mark all read |
| DELETE | `/notify/{id}` | Yes | Delete notification |
| GET | `/notify/stats` | Yes | Notification statistics |

---

## Password Rules

Passwords must be:
- At least 8 characters
- Contain at least one uppercase letter
- Contain at least one digit

Example: `SecurePass1`

---

## Troubleshooting

**Services won't start / keep restarting**
```bash
docker compose logs auth_service   # Check for errors
```

**Database connection errors**
- Make sure you ran `docker compose up -d` before `init_db.py`
- Wait 30s for MySQL to be fully ready
- Check MySQL is healthy: `docker compose ps`

**Port 80 already in use**
- Stop any local web server (Apache/Nginx)
- Or change `"80:80"` to `"8080:80"` in `docker-compose.yml` and visit http://localhost:8080

**Port 3307 already in use**
- Change `"3307:3306"` to another port in `docker-compose.yml`

**Full reset**
```bash
docker compose down -v           # Remove containers + volumes
docker compose up --build -d     # Rebuild from scratch
sleep 30
docker compose exec auth_service python init_db.py
```

---

## Project Structure

```
cloudfind/
├── auth_service/          # User auth & JWT tokens
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── item_service/          # Lost/found item management
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── search_service/        # Fuzzy search & item matching
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── notification_service/  # In-app notifications
│   ├── main.py
│   ├── requirements.txt
│   └── Dockerfile
├── shared_db/             # Shared SQLAlchemy models & DB config
│   ├── models.py
│   ├── config.py
│   └── __init__.py
├── frontend/              # Static HTML/CSS/JS
│   ├── index.html
│   ├── search.html
│   ├── item.html
│   ├── post-item.html
│   ├── my-items.html
│   ├── notifications.html
│   ├── login.html
│   ├── api.js
│   └── style.css
├── nginx/
│   └── nginx.conf
├── docker-compose.yml
├── init_db.py             # DB initialisation + seed data
├── .env                   # Secret config (never commit)
├── .env.example           # Config template
└── README.md
```
