# Backend Setup & Development

## Quick Start (with Docker)

```bash
cd /Users/mohitpunia/Services/drip-feed-app-backend
docker-compose up -d
```

Services will be available at:
- **Backend API**: http://localhost:8001
- **API Docs**: http://localhost:8001/docs
- **MongoDB**: mongodb://localhost:27017

## Local Development (without Docker)

```bash
# Install dependencies
pip install -r requirements.txt

# Set up environment
cp .env.docker .env

# Run backend
cd /Users/mohitpunia/Services/drip-feed-app-backend
uvicorn server:app --reload --port 8001
```

## Environment Variables

Create or update `.env`:
```
MONGO_URL=mongodb://localhost:27017/drip-feed-app
DB_NAME=snapstudio
CLAUDE_API_KEY=your-key-here
JWT_SECRET=dev-secret-change-in-prod
STABILITY_API_KEY=your-key-here
BACKEND_URL=http://localhost:8001
```

## Docker Commands

```bash
# Start services
docker-compose up -d

# View logs
docker-compose logs -f backend
docker-compose logs -f mongodb

# Stop services
docker-compose down

# Rebuild after code changes
docker-compose up -d --build backend

# Remove all data
docker-compose down -v
```

## Project Structure

```
backend/
├── server.py               # Main FastAPI app
├── requirements.txt        # Python dependencies
├── Dockerfile              # Container image
├── docker-compose.yml      # MongoDB + Backend
├── .env                    # Environment config
├── static/
│   └── images/             # Generated images
└── tests/                  # Test suite
```

## Testing

```bash
# Run tests
pytest tests/

# With coverage
pytest --cov tests/
```

## API Documentation

Once running, visit http://localhost:8001/docs for interactive API docs.

## Database

MongoDB is automatically started with `docker-compose up`. Data persists in the `mongodb_data` volume.

To connect to MongoDB:
```bash
# From local machine
mongosh mongodb://localhost:27017/snapstudio

# From Docker container
docker exec -it snapstudio-mongodb mongosh
```

## Architecture

- **Framework**: FastAPI
- **Database**: MongoDB (with motor async driver)
- **Auth**: JWT (HS256)
- **AI Models**:
  - Outfit scoring: Claude Sonnet
  - Try-on generation: Gemini
- **File Storage**: Local filesystem (`static/images/`)

## Key Routes

- `GET /api/health` — Health check
- `POST /api/auth/signup` — User registration
- `POST /api/auth/login` — User login
- `GET /api/feed` — Get outfit posts
- `POST /api/posts` — Create post
- `POST /api/score` — Score outfit
- `POST /api/tryon` — Generate try-on

## Development Tips

- Changes auto-reload with `--reload` flag
- API docs at `http://localhost:8001/docs`
- All requests require JWT token in header
- MongoDB collections: `users`, `posts`, `likes`, `comments`, `tryons`
