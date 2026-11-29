import os
import uuid
import json
import logging
import base64
import smtplib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import List, Optional
from io import BytesIO
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from PIL import Image, ImageDraw, ImageFont
import requests

from fastapi import FastAPI, APIRouter, HTTPException, Depends, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field, EmailStr
from dotenv import load_dotenv
import bcrypt
import jwt

import anthropic as _anthropic

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / ".env")
IMAGES_DIR = ROOT_DIR / "static" / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------
# Config
# ------------------------------------------------------------------
MONGO_URL = os.environ["MONGO_URL"]
DB_NAME = os.environ["DB_NAME"]
ANTHROPIC_API_KEY = os.environ.get("CLAUDE_API_KEY", "")
STABILITY_API_KEY = os.environ.get("STABILITY_API_KEY", "")
JWT_SECRET = os.environ.get("JWT_SECRET", "dev-secret")
JWT_ALGORITHM = os.environ.get("JWT_ALGORITHM", "HS256")
JWT_EXPIRES_DAYS = 30
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8001")
GMAIL_EMAIL = os.environ.get("GMAIL_EMAIL", "")
GMAIL_APP_PASSWORD = os.environ.get("GMAIL_APP_PASSWORD", "")

client = AsyncIOMotorClient(MONGO_URL)
db = client[DB_NAME]

app = FastAPI(title="SnapStudio API")
api_router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger("snapstudio")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat()


# ------------------------------------------------------------------
# Models
# ------------------------------------------------------------------
class RequestOtpIn(BaseModel):
    email: EmailStr
    phone: str = Field(min_length=10, max_length=15)


class VerifyOtpIn(BaseModel):
    email: EmailStr
    phone: str
    otp: str = Field(min_length=4, max_length=6)


class SignupIn(BaseModel):
    email: EmailStr
    phone: str
    password: str = Field(min_length=6)
    username: str = Field(min_length=2, max_length=30)
    name: str = Field(min_length=1, max_length=60)
    otp_verified: bool = True  # Must be verified before signup


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class GoogleAuthIn(BaseModel):
    id_token: str


class UserPublic(BaseModel):
    id: str
    email: str
    phone: str
    username: str
    name: str
    bio: Optional[str] = ""
    avatar: Optional[str] = ""
    created_at: str


class AuthOut(BaseModel):
    token: str
    user: UserPublic


class OtpResponseOut(BaseModel):
    message: str
    expires_in: int


class PostCreateIn(BaseModel):
    image_base64: str
    caption: str = ""
    tags: List[str] = []
    occasion: Optional[str] = ""
    is_post_private: bool = False
    is_score_private: bool = False


class Scores(BaseModel):
    style: int
    photo: int
    trend: int
    overall: int


class PostOut(BaseModel):
    id: str
    user: UserPublic
    image_url: str
    caption: str
    tags: List[str]
    occasion: str
    scores: Scores
    ai_feedback: str
    ai_tips: List[str]
    like_count: int
    comment_count: int
    liked_by_me: bool
    is_post_private: bool
    is_score_private: bool
    created_at: str


class CommentIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class CommentOut(BaseModel):
    id: str
    post_id: str
    user: UserPublic
    text: str
    created_at: str


class TryOnIn(BaseModel):
    selfie_base64: str
    outfit_prompt: str = ""


class TryOnOut(BaseModel):
    image_base64: str
    notes: str


class TryOnOutMultiple(BaseModel):
    images: List[TryOnOut]


class ScoreIn(BaseModel):
    image_base64: str
    caption: str = ""
    occasion: Optional[str] = ""


class ScoreOut(BaseModel):
    scores: Scores
    ai_feedback: str
    ai_tips: List[str]


# ------------------------------------------------------------------
# Auth utils
# ------------------------------------------------------------------
def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode("utf-8"), hashed.encode("utf-8"))
    except Exception:
        return False


def create_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "iat": int(now_utc().timestamp()),
        "exp": int((now_utc() + timedelta(days=JWT_EXPIRES_DAYS)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def generate_otp() -> str:
    """Generate a 6-digit OTP"""
    import random
    return str(random.randint(100000, 999999))


def _send_email_sync(gmail_email: str, gmail_password: str, to_email: str, otp: str) -> bool:
    """Synchronous email sending (runs in thread pool)"""
    try:
        msg = MIMEMultipart()
        msg["From"] = gmail_email
        msg["To"] = to_email
        msg["Subject"] = "Your OTP for Account Verification"

        body = f"""Hello,

Your One-Time Password (OTP) for account verification is:

{otp}

This OTP is valid for 10 minutes. If you didn't request this code, please ignore this email.

Best regards,
SnapStudio Team"""

        msg.attach(MIMEText(body, "plain"))

        # Try port 587 first (STARTTLS), fall back to 465 (SSL)
        try:
            server = smtplib.SMTP("smtp.gmail.com", 587, timeout=10)
            server.starttls()
            server.login(gmail_email, gmail_password)
            server.send_message(msg)
            server.quit()
        except Exception as e1:
            logger.warning(f"Port 587 failed, trying 465: {e1}")
            server = smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10)
            server.login(gmail_email, gmail_password)
            server.send_message(msg)
            server.quit()

        logger.info(f"OTP email sent to {to_email}")
        return True
    except Exception as e:
        logger.error(f"Failed to send OTP email: {e}")
        return False


async def send_otp(email: str, phone: str, otp: str) -> bool:
    """Send OTP via email and store in database"""
    try:
        otp_record = {
            "email": email.lower().strip(),
            "phone": phone.strip(),
            "otp": otp,
            "created_at": now_utc(),
            "expires_at": now_utc() + timedelta(minutes=10),
            "verified": False,
        }
        await db.otp_requests.replace_one(
            {"email": email.lower().strip(), "phone": phone.strip()},
            otp_record,
            upsert=True
        )

        # Send email in background thread to not block async loop
        if GMAIL_EMAIL and GMAIL_APP_PASSWORD:
            import asyncio
            asyncio.create_task(_send_email_in_background(email, otp))
        else:
            logger.warning("Gmail credentials not configured, OTP not sent via email")

        logger.info(f"OTP created for {email}: {otp}")
        return True
    except Exception as e:
        logger.error(f"Failed to create OTP: {e}")
        return False


async def _send_email_in_background(email: str, otp: str):
    """Send email in background without blocking"""
    import asyncio
    try:
        await asyncio.to_thread(_send_email_sync, GMAIL_EMAIL, GMAIL_APP_PASSWORD, email, otp)
    except Exception as e:
        logger.error(f"Background email send failed: {e}")


async def verify_otp(email: str, phone: str, otp: str) -> dict:
    """Verify OTP and mark as verified. Returns dict with status and details."""
    try:
        otp_record = await db.otp_requests.find_one({
            "email": email.lower().strip(),
            "phone": phone.strip(),
        })

        if not otp_record:
            logger.warning(f"OTP record not found for {email}/{phone}")
            return {"verified": False, "reason": "record_not_found"}

        # Check if OTP expired
        expires_at = otp_record["expires_at"]
        if isinstance(expires_at, str):
            from datetime import datetime as dt
            expires_at = dt.fromisoformat(expires_at)

        # Ensure expires_at is timezone-aware (UTC)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        elif expires_at.tzinfo != timezone.utc:
            expires_at = expires_at.astimezone(timezone.utc)

        current_time = now_utc()
        logger.info(f"Checking OTP expiration: expires_at={expires_at}, now={current_time}")

        if expires_at < current_time:
            logger.warning(f"OTP expired for {email}/{phone}")
            return {"verified": False, "reason": "otp_expired"}

        # Check if OTP matches
        if otp_record["otp"] != otp:
            logger.warning(f"OTP mismatch for {email}/{phone}. Got: {otp}, Expected: {otp_record['otp']}")
            return {"verified": False, "reason": "otp_mismatch"}

        # Mark as verified
        await db.otp_requests.update_one(
            {"email": email.lower().strip(), "phone": phone.strip()},
            {"$set": {"verified": True}}
        )
        logger.info(f"OTP verified successfully for {email}/{phone}")
        return {"verified": True, "reason": "success"}
    except Exception as e:
        logger.error(f"OTP verification failed: {e}")
        return {"verified": False, "reason": "error"}


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
) -> dict:
    if not credentials:
        raise HTTPException(status_code=401, detail="Missing authentication token")
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = payload.get("sub")
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def user_public(u: dict) -> UserPublic:
    return UserPublic(
        id=u["id"],
        email=u["email"],
        phone=u.get("phone", ""),
        username=u["username"],
        name=u["name"],
        bio=u.get("bio", ""),
        avatar=u.get("avatar", ""),
        created_at=u.get("created_at", ""),
    )


# ------------------------------------------------------------------
# AI helpers
# ------------------------------------------------------------------
def _clamp_score(v) -> int:
    try:
        n = int(v)
    except Exception:
        return 70
    return max(0, min(100, n))


def _parse_data_url(b64: str):
    """Return (media_type, clean_b64) from a data URL or raw base64."""
    if "," in b64 and b64.strip().startswith("data:"):
        header, data = b64.split(",", 1)
        media_type = "image/jpeg"
        if ";" in header:
            mime_part = header.split(";")[0].replace("data:", "")
            if mime_part:
                media_type = mime_part
        return media_type, data
    return "image/jpeg", b64


def _strip_data_url(b64: str) -> str:
    _, clean = _parse_data_url(b64)
    return clean


def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
    """Save base64 image to disk and return URL. image_type: 'post', 'avatar', 'tryon'."""
    try:
        _, clean_b64 = _parse_data_url(image_base64)
        image_id = str(uuid.uuid4())
        filename = f"{image_type}-{image_id}.jpg"
        filepath = IMAGES_DIR / filename
        image_data = base64.b64decode(clean_b64)
        filepath.write_bytes(image_data)
        return f"/images/{filename}"
    except Exception as e:
        logger.exception("Failed to save image: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save image")


async def _validate_avatar_is_person(image_base64: str) -> tuple:
    """Return (is_valid, rejection_reason). Uses Claude to check the photo contains a real person."""
    if not ANTHROPIC_API_KEY:
        return True, None
    try:
        media_type, clean_b64 = _parse_data_url(image_base64)
        client = _get_anthropic_client()
        response = await client.messages.create(
            model="claude-opus-4-7",
            max_tokens=64,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": media_type, "data": clean_b64},
                    },
                    {
                        "type": "text",
                        "text": (
                            "Does this image clearly show a real human person's face or body? "
                            "Reply with exactly one word: YES or NO."
                        ),
                    },
                ],
            }],
        )
        answer = response.content[0].text.strip().upper() if response.content else "NO"
        if answer.startswith("YES"):
            return True, None
        return False, "Profile picture must be a photo of a real person."
    except _anthropic.BadRequestError:
        # Claude couldn't process the image — treat as invalid
        return False, "Could not read the image. Please upload a clear photo of yourself."
    except Exception as e:
        # Transient error (network, timeout) — fail open so users aren't blocked
        logger.exception("Avatar validation failed: %s", e)
        return True, None


def _get_anthropic_client() -> _anthropic.AsyncAnthropic:
    return _anthropic.AsyncAnthropic(api_key=ANTHROPIC_API_KEY)


async def score_outfit_with_ai(image_base64: str, caption: str, occasion: str) -> dict:
    """Use Claude Opus 4.7 (vision) to score an outfit image and return JSON."""
    if not ANTHROPIC_API_KEY:
        return {
            "style": 75, "photo": 75, "trend": 75, "overall": 75,
            "feedback": "AI scoring unavailable — no API key configured.",
            "tips": [],
        }
    system = (
        "You are SnapStudio, an elite fashion editor AI. You rate outfit photos with a sharp, "
        "honest editorial voice. Always respond with STRICT JSON only, no prose outside JSON."
    )
    prompt = (
        "Analyze the outfit in this photo and return STRICT JSON with this exact schema:\n"
        "{\n"
        '  "style": int 0-100,      // coordination, silhouette, color harmony, fit\n'
        '  "photo": int 0-100,      // lighting, composition, sharpness, background\n'
        '  "trend": int 0-100,      // alignment with current fashion trends\n'
        '  "feedback": string,      // 2-3 sentences, editorial tone, specific and honest\n'
        '  "tips": [string, string] // 2 concise actionable improvement tips\n'
        "}\n"
        f'Caption: "{caption}"\n'
        f'Occasion: "{occasion}"\n'
        "Return JSON ONLY."
    )
    try:
        media_type, clean_b64 = _parse_data_url(image_base64)
        client = _get_anthropic_client()
        response = await client.messages.create(
            model="claude-opus-4-7",
            max_tokens=1024,
            system=system,
            messages=[{
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": clean_b64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }],
        )
        text = response.content[0].text if response.content else ""
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1:
            raise ValueError("No JSON in response")
        data = json.loads(text[start : end + 1])
        style = _clamp_score(data.get("style", 70))
        photo = _clamp_score(data.get("photo", 70))
        trend = _clamp_score(data.get("trend", 70))
        overall = round((style + photo + trend) / 3)
        tips = data.get("tips", [])
        if not isinstance(tips, list):
            tips = []
        tips = [str(t) for t in tips][:3]
        return {
            "style": style, "photo": photo, "trend": trend, "overall": overall,
            "feedback": str(data.get("feedback", ""))[:600],
            "tips": tips,
        }
    except Exception as e:
        logger.exception("AI scoring failed: %s", e)
        return {
            "style": 72, "photo": 74, "trend": 70, "overall": 72,
            "feedback": "We could not get a full AI reading of this fit right now. Solid upload — try brighter lighting and a full-body frame next time.",
            "tips": ["Use even natural light", "Frame head-to-toe for outfit posts"],
        }


async def generate_tryon_image(selfie_base64: str, outfit_prompt: str) -> dict:
    """Use Claude to enhance prompt, then Stable Diffusion to generate try-on image."""
    if not ANTHROPIC_API_KEY or not STABILITY_API_KEY:
        raise HTTPException(status_code=500, detail="API keys not configured")
    try:
        media_type, clean_b64 = _parse_data_url(selfie_base64)


        # Use user's outfit prompt directly for image generation
        # Generate image with Stable Diffusion v2beta (image-to-image)
        url = "https://api.stability.ai/v2beta/stable-image/generate/sd3"
        headers = {
            "authorization": f"Bearer {STABILITY_API_KEY}",
            "accept": "image/*"
        }

        # Convert base64 to bytes for image-to-image
        try:
            media_type, clean_b64 = _parse_data_url(clean_b64)
            image_bytes = base64.b64decode(clean_b64)

            files = {
                "image": ("selfie.jpg", image_bytes, "image/jpeg")
            }
            data = {
                "mode": "image-to-image",
                "prompt": f"I want person in input image to have new outfit which is {outfit_prompt}. Don’t change face, age, color and gender. Keep it same as shown in input image",
                "strength": 0.85,
                "output_format": "png"
            }

            resp = requests.post(url, headers=headers, files=files, data=data, timeout=60)
            if resp.status_code == 200:
                img_b64 = base64.b64encode(resp.content).decode()
                return {"image_base64": img_b64, "notes": f"Generated outfit with: {outfit_prompt}"}
            else:
                logger.error(f"Stable Diffusion error: {resp.status_code} - {resp.text}")
        except Exception as e:
            logger.error(f"Stable Diffusion request failed: {e}")

        # Fallback: Create styled text image if API fails
        logger.info("Falling back to text-based image generation")
        img = Image.new("RGB", (1080, 1440), color=(10, 10, 12))
        draw = ImageDraw.Draw(img)

        # Draw border
        draw.rectangle([(40, 40), (1040, 1400)], outline=(100, 100, 100), width=2)

        # Draw title
        draw.text((60, 70), "VIRTUAL TRY-ON", fill=(212, 255, 38))
        draw.line([(60, 110), (1020, 110)], fill=(100, 100, 100), width=1)

        # Draw outfit prompt
        y = 150
        draw.text((60, y), "OUTFIT DETAILS", fill=(212, 255, 38))
        y = 200
        outfit_text = outfit_prompt if outfit_prompt else "Custom selection"
        for line in outfit_text.split("\n")[:4]:
            if line.strip() and y < 350:
                wrapped = [line[i:i+70] for i in range(0, len(line), 70)]
                for subline in wrapped:
                    draw.text((80, y), subline, fill=(220, 220, 220))
                    y += 35

        # Draw AI analysis
        y = max(y + 40, 380)
        draw.text((60, y), "AI STYLING ANALYSIS", fill=(212, 255, 38))
        draw.line([(60, y + 35), (1020, y + 35)], fill=(100, 100, 100), width=1)

        y += 75
        for sentence in outfit_prompt.split(". "):
            if sentence.strip() and y < 1350:
                wrapped = [sentence[i:i+75] for i in range(0, len(sentence), 75)]
                for subline in wrapped:
                    if y < 1350:
                        draw.text((80, y), subline.strip(), fill=(200, 200, 200))
                        y += 40

        # Convert to base64
        buffer = BytesIO()
        img.save(buffer, format="PNG")
        img_b64 = base64.b64encode(buffer.getvalue()).decode()

        return {"image_base64": img_b64, "notes": outfit_prompt}

    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Try-on generation failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Try-on failed: {e}")


# ------------------------------------------------------------------
# Routes - Auth
# ------------------------------------------------------------------
@api_router.get("/")
async def root():
    return {"service": "SnapStudio API", "status": "ok"}


# ------------------------------------------------------------------
# Routes - Authentication
# ------------------------------------------------------------------
@api_router.post("/auth/request-otp", response_model=OtpResponseOut)
async def request_otp(body: RequestOtpIn):
    """Request OTP for phone verification"""
    email = body.email.lower().strip()
    phone = body.phone.strip()

    # Check if email or phone already exists
    existing = await db.users.find_one({"$or": [{"email": email}, {"phone": phone}]})
    if existing:
        raise HTTPException(status_code=400, detail="Email or phone number already registered")

    # Generate and send OTP
    otp = generate_otp()
    success = await send_otp(email, phone, otp)

    if not success:
        raise HTTPException(status_code=500, detail="Failed to send OTP")

    return OtpResponseOut(message="OTP sent successfully", expires_in=600)


@api_router.post("/auth/verify-otp", response_model=dict)
async def verify_otp_endpoint(body: VerifyOtpIn):
    """Verify OTP"""
    email = body.email.lower().strip()
    phone = body.phone.strip()
    otp = body.otp.strip()

    result = await verify_otp(email, phone, otp)
    if not result.get("verified"):
        raise HTTPException(status_code=400, detail="Invalid or expired OTP")

    return {"message": "OTP verified successfully", "verified": True}


@api_router.post("/auth/signup", response_model=AuthOut)
async def signup(body: SignupIn):
    """Create account with verified phone and email"""
    email = body.email.lower().strip()
    phone = body.phone.strip()
    username = body.username.strip().lower()

    # Check if OTP was verified
    otp_record = await db.otp_requests.find_one({
        "email": email,
        "phone": phone,
        "verified": True
    })
    if not otp_record:
        raise HTTPException(status_code=400, detail="Phone not verified. Please verify OTP first")

    # Check if email or phone already exists
    existing = await db.users.find_one({"$or": [{"email": email}, {"phone": phone}, {"username": username}]})
    if existing:
        raise HTTPException(status_code=400, detail="Email, phone, or username already in use")

    user_id = str(uuid.uuid4())
    doc = {
        "id": user_id,
        "email": email,
        "phone": phone,
        "username": username,
        "name": body.name.strip(),
        "password_hash": hash_password(body.password),
        "bio": "",
        "avatar": "",
        "created_at": iso(now_utc()),
    }
    await db.users.insert_one(doc)

    # Clean up OTP record
    await db.otp_requests.delete_one({"email": email, "phone": phone})

    return AuthOut(token=create_token(user_id), user=user_public(doc))


@api_router.post("/auth/login", response_model=AuthOut)
async def login(body: LoginIn):
    email = body.email.lower().strip()
    user = await db.users.find_one({"email": email}, {"_id": 0})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return AuthOut(token=create_token(user["id"]), user=user_public(user))


@api_router.get("/auth/me", response_model=UserPublic)
async def me(current=Depends(get_current_user)):
    return user_public(current)


# ------------------------------------------------------------------
# Routes - Posts
# ------------------------------------------------------------------
async def _post_to_out(post: dict, viewer_id: Optional[str]) -> PostOut:
    user = await db.users.find_one({"id": post["user_id"]}, {"_id": 0})
    if not user:
        user = {"id": post["user_id"], "email": "", "username": "unknown", "name": "Unknown", "bio": "", "avatar": "", "created_at": ""}
    liked = False
    if viewer_id:
        liked = bool(await db.likes.find_one({"post_id": post["id"], "user_id": viewer_id}))
    scores_data = post.get("scores", {})
    if not scores_data:
        scores_data = {"style": 0, "photo": 0, "trend": 0, "overall": 0}

    # Keep ai_tips private - only show to post owner
    is_owner = viewer_id == post["user_id"]
    ai_tips = post.get("ai_tips", []) if is_owner else []

    return PostOut(
        id=post["id"],
        user=user_public(user),
        image_url=post.get("image_url", post.get("image_base64", "")),
        caption=post.get("caption", ""),
        tags=post.get("tags", []),
        occasion=post.get("occasion", ""),
        scores=Scores(**scores_data),
        ai_feedback=post.get("ai_feedback", ""),
        ai_tips=ai_tips,
        like_count=post.get("like_count", 0),
        comment_count=post.get("comment_count", 0),
        liked_by_me=liked,
        is_post_private=post.get("is_post_private", False),
        is_score_private=post.get("is_score_private", False),
        created_at=post["created_at"],
    )


@api_router.post("/score-outfit", response_model=ScoreOut)
async def score_outfit(body: ScoreIn, current=Depends(get_current_user)):
    if not body.image_base64:
        raise HTTPException(status_code=400, detail="Image required")
    try:
        ai = await score_outfit_with_ai(body.image_base64, body.caption, body.occasion or "")
        return ScoreOut(
            scores=Scores(**{
                "style": ai["style"],
                "photo": ai["photo"],
                "trend": ai["trend"],
                "overall": ai["overall"],
            }),
            ai_feedback=ai["feedback"],
            ai_tips=ai["tips"],
        )
    except Exception as e:
        logger.exception("Scoring failed: %s", e)
        raise HTTPException(status_code=500, detail=f"Scoring failed: {e}")


@api_router.post("/posts", response_model=PostOut)
async def create_post(body: PostCreateIn, current=Depends(get_current_user)):
    if not body.image_base64:
        raise HTTPException(status_code=400, detail="Image required")
    ai = await score_outfit_with_ai(body.image_base64, body.caption, body.occasion or "")
    image_url = _save_image_and_get_url(body.image_base64, "post")
    post_id = str(uuid.uuid4())
    doc = {
        "id": post_id,
        "user_id": current["id"],
        "image_url": image_url,
        "caption": body.caption,
        "tags": [t.strip().lower().lstrip("#") for t in body.tags if t.strip()][:10],
        "occasion": body.occasion or "",
        "scores": {
            "style": ai["style"], "photo": ai["photo"], "trend": ai["trend"], "overall": ai["overall"],
        },
        "ai_feedback": ai["feedback"],
        "ai_tips": ai["tips"],
        "like_count": 0,
        "comment_count": 0,
        "is_post_private": body.is_post_private,
        "is_score_private": body.is_score_private,
        "created_at": iso(now_utc()),
    }
    await db.posts.insert_one(doc)
    return await _post_to_out(doc, current["id"])


@api_router.get("/posts", response_model=List[PostOut])
async def list_posts(limit: int = 30, current_user_id: Optional[str] = None,
                     credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)):
    viewer_id = None
    if credentials:
        try:
            payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            viewer_id = payload.get("sub")
        except jwt.PyJWTError:
            viewer_id = None
    query = {"$or": [{"is_post_private": False}, {"user_id": viewer_id}]}
    cursor = db.posts.find(query, {"_id": 0}).sort("created_at", -1).limit(max(1, min(limit, 50)))
    posts = await cursor.to_list(length=50)
    return [await _post_to_out(p, viewer_id) for p in posts]


@api_router.get("/posts/{post_id}", response_model=PostOut)
async def get_post(post_id: str,
                   credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)):
    viewer_id = None
    if credentials:
        try:
            payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            viewer_id = payload.get("sub")
        except jwt.PyJWTError:
            viewer_id = None
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    return await _post_to_out(post, viewer_id)


@api_router.post("/posts/{post_id}/like")
async def toggle_like(post_id: str, current=Depends(get_current_user)):
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    existing = await db.likes.find_one({"post_id": post_id, "user_id": current["id"]})
    if existing:
        await db.likes.delete_one({"post_id": post_id, "user_id": current["id"]})
        await db.posts.update_one({"id": post_id}, {"$inc": {"like_count": -1}})
        liked = False
    else:
        await db.likes.insert_one({
            "id": str(uuid.uuid4()),
            "post_id": post_id,
            "user_id": current["id"],
            "created_at": iso(now_utc()),
        })
        await db.posts.update_one({"id": post_id}, {"$inc": {"like_count": 1}})
        liked = True
    updated = await db.posts.find_one({"id": post_id}, {"_id": 0})
    return {"liked": liked, "like_count": max(0, updated.get("like_count", 0))}


@api_router.post("/posts/{post_id}/comments", response_model=CommentOut)
async def add_comment(post_id: str, body: CommentIn, current=Depends(get_current_user)):
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    c_id = str(uuid.uuid4())
    doc = {
        "id": c_id,
        "post_id": post_id,
        "user_id": current["id"],
        "text": body.text.strip(),
        "created_at": iso(now_utc()),
    }
    await db.comments.insert_one(doc)
    await db.posts.update_one({"id": post_id}, {"$inc": {"comment_count": 1}})
    return CommentOut(
        id=c_id, post_id=post_id, user=user_public(current),
        text=doc["text"], created_at=doc["created_at"],
    )


@api_router.get("/posts/{post_id}/comments", response_model=List[CommentOut])
async def list_comments(post_id: str):
    comments = await db.comments.find({"post_id": post_id}, {"_id": 0}).sort("created_at", 1).to_list(200)
    out: List[CommentOut] = []
    for c in comments:
        u = await db.users.find_one({"id": c["user_id"]}, {"_id": 0})
        if not u:
            continue
        out.append(CommentOut(
            id=c["id"], post_id=c["post_id"], user=user_public(u),
            text=c["text"], created_at=c["created_at"],
        ))
    return out


# ------------------------------------------------------------------
# Routes - Users
@api_router.delete("/posts/{post_id}")
async def delete_post(post_id: str, current=Depends(get_current_user)):
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post["user_id"] != current["id"]:
        raise HTTPException(status_code=403, detail="You can only delete your own posts")

    await db.posts.delete_one({"id": post_id})
    await db.comments.delete_many({"post_id": post_id})
    await db.likes.delete_many({"post_id": post_id})

    return {"deleted": True}


class PostPrivacyIn(BaseModel):
    is_post_private: Optional[bool] = None
    is_score_private: Optional[bool] = None


@api_router.patch("/posts/{post_id}/privacy", response_model=PostOut)
async def update_post_privacy(post_id: str, body: PostPrivacyIn, current=Depends(get_current_user)):
    post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")
    if post["user_id"] != current["id"]:
        raise HTTPException(status_code=403, detail="You can only update your own posts")

    updates: dict = {}
    if body.is_post_private is not None:
        updates["is_post_private"] = body.is_post_private
    if body.is_score_private is not None:
        updates["is_score_private"] = body.is_score_private

    if updates:
        await db.posts.update_one({"id": post_id}, {"$set": updates})

    updated_post = await db.posts.find_one({"id": post_id}, {"_id": 0})
    return await _post_to_out(updated_post, current["id"])


# ------------------------------------------------------------------
class UserUpdateIn(BaseModel):
    name: Optional[str] = None
    bio: Optional[str] = None
    avatar: Optional[str] = None


@api_router.patch("/users/me", response_model=UserPublic)
async def update_me(body: UserUpdateIn, current=Depends(get_current_user)):
    updates: dict = {}
    if body.name is not None:
        updates["name"] = body.name.strip()
    if body.bio is not None:
        updates["bio"] = body.bio.strip()
    if body.avatar is not None:
        is_valid, reason = await _validate_avatar_is_person(body.avatar)
        if not is_valid:
            raise HTTPException(status_code=422, detail=reason)
        avatar_url = _save_image_and_get_url(body.avatar, "avatar")
        updates["avatar"] = avatar_url
    if updates:
        await db.users.update_one({"id": current["id"]}, {"$set": updates})
    updated = await db.users.find_one({"id": current["id"]}, {"_id": 0})
    return user_public(updated)


@api_router.get("/users/{user_id}")
async def get_user(user_id: str,
                   credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme)):
    viewer_id = None
    if credentials:
        try:
            payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
            viewer_id = payload.get("sub")
        except jwt.PyJWTError:
            viewer_id = None
    user = await db.users.find_one({"id": user_id}, {"_id": 0})
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    is_own_profile = viewer_id == user_id
    post_query = {"user_id": user_id}
    if not is_own_profile:
        post_query["is_post_private"] = False
    post_count = await db.posts.count_documents(post_query)
    posts = await db.posts.find(post_query, {"_id": 0}).sort("created_at", -1).limit(50).to_list(50)
    post_outs = [await _post_to_out(p, viewer_id) for p in posts]
    avg = 0
    if posts:
        avg = round(sum(p["scores"]["overall"] for p in posts) / len(posts))
    return {
        "user": user_public(user).model_dump(),
        "post_count": post_count,
        "avg_score": avg,
        "posts": [p.model_dump() for p in post_outs],
    }


# ------------------------------------------------------------------
# Routes - AI Try-on
# ------------------------------------------------------------------
@api_router.post("/tryon", response_model=TryOnOutMultiple)
async def try_on(body: TryOnIn, current=Depends(get_current_user)):
    if not body.selfie_base64:
        raise HTTPException(status_code=400, detail="Selfie required")

    prompts = []
    if body.outfit_prompt.strip():
        prompts = [body.outfit_prompt.strip()]
    else:
        liked_posts = await db.likes.find({"user_id": current["id"]}).to_list(50)
        if not liked_posts:
            raise HTTPException(status_code=400, detail="Provide outfit prompt or like some posts first")

        post_ids = [like["post_id"] for like in liked_posts[:5]]
        posts = await db.posts.find({"id": {"$in": post_ids}}, {"_id": 0}).to_list(5)

        for post in posts:
            parts = []
            if post.get("caption"):
                parts.append(post["caption"])
            if post.get("tags"):
                parts.append(f"Style: {', '.join(post['tags'])}")
            if post.get("occasion"):
                parts.append(f"For: {post['occasion']}")
            if parts:
                prompts.append(" - ".join(parts))

    if not prompts:
        raise HTTPException(status_code=400, detail="Could not generate outfit prompts")

    images = []
    for prompt in prompts:
        try:
            result = await generate_tryon_image(body.selfie_base64, prompt)
            images.append(TryOnOut(**result))
            await db.tryons.insert_one({
                "id": str(uuid.uuid4()),
                "user_id": current["id"],
                "outfit_prompt": prompt,
                "image_base64": result["image_base64"],
                "created_at": iso(now_utc()),
            })
        except Exception as e:
            logger.warning(f"Failed to generate image for prompt '{prompt}': {e}")
            continue

    if not images:
        raise HTTPException(status_code=500, detail="Failed to generate outfit images")

    return TryOnOutMultiple(images=images)


# ------------------------------------------------------------------
app.include_router(api_router)
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("shutdown")
async def shutdown_db_client():
    client.close()
