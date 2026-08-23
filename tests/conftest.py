import os
import base64
import io
import random
import pytest
import requests
from PIL import Image

BASE_URL = os.environ.get("EXPO_PUBLIC_BACKEND_URL", "").rstrip("/")
if not BASE_URL:
    # fallback to frontend/.env if not exported
    try:
        from pathlib import Path
        env_path = Path("/app/frontend/.env")
        for line in env_path.read_text().splitlines():
            if line.startswith("EXPO_PUBLIC_BACKEND_URL="):
                BASE_URL = line.split("=", 1)[1].strip().strip('"').rstrip("/")
                break
    except Exception:
        pass

assert BASE_URL, "EXPO_PUBLIC_BACKEND_URL must be set"


@pytest.fixture(scope="session")
def base_url():
    return BASE_URL


@pytest.fixture(scope="session")
def api_client():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


def _make_realistic_image_b64() -> str:
    """Generate a real JPEG with visual features (gradient + shapes)."""
    img = Image.new("RGB", (256, 384), color=(30, 30, 40))
    pixels = img.load()
    # gradient background
    for y in range(384):
        for x in range(256):
            pixels[x, y] = ((x * 255) // 256, (y * 255) // 384, 120)
    # Add some shapes to simulate outfit features
    from PIL import ImageDraw
    d = ImageDraw.Draw(img)
    d.rectangle([60, 100, 196, 260], fill=(40, 40, 60), outline=(220, 220, 220), width=3)
    d.ellipse([100, 40, 156, 96], fill=(210, 180, 160), outline=(80, 50, 30), width=2)
    d.rectangle([80, 260, 176, 360], fill=(20, 20, 30), outline=(200, 200, 200), width=2)
    # noise
    for _ in range(3000):
        x, y = random.randint(0, 255), random.randint(0, 383)
        d.point((x, y), fill=(random.randint(0, 255), random.randint(0, 255), random.randint(0, 255)))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode("utf-8")


@pytest.fixture(scope="session")
def sample_image_b64():
    return _make_realistic_image_b64()


@pytest.fixture(scope="session")
def demo_token(api_client, base_url):
    r = api_client.post(f"{base_url}/api/auth/login", json={
        "email": "demo@dripscore.app",
        "password": "test1234",
    })
    assert r.status_code == 200, f"Demo login failed: {r.status_code} {r.text}"
    return r.json()["token"]


@pytest.fixture(scope="session")
def demo_user(api_client, base_url, demo_token):
    r = api_client.get(f"{base_url}/api/auth/me",
                       headers={"Authorization": f"Bearer {demo_token}"})
    assert r.status_code == 200
    return r.json()
