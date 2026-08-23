# Configurable Image Storage Setup

A flexible, abstraction-based storage system that supports multiple backends (Local, S3, Cloudinary, GCS).

## 🎯 Quick Start

### Default (Local Storage - No Setup Needed)
Works exactly as before. No configuration required.

```bash
# Just run the app - uses local storage by default
docker-compose up -d
```

### Switch to Cloudinary (Easiest Cloud Option)

1. **Sign up:** https://cloudinary.com (free tier: 10GB)
2. **Get credentials** from dashboard
3. **Update `.env`:**
   ```
   STORAGE_TYPE=cloudinary
   STORAGE_CLOUDINARY_NAME=your_cloud_name
   STORAGE_CLOUDINARY_KEY=your_api_key
   STORAGE_CLOUDINARY_SECRET=your_api_secret
   ```
4. **Install dependency:**
   ```bash
   pip install cloudinary
   ```
5. **Restart:** `docker-compose restart backend`

Done! Images now upload to Cloudinary automatically.

---

## 📋 Available Storage Backends

### 1. **Local Storage** (Default)
```
STORAGE_TYPE=local
STORAGE_LOCAL_DIR=./static/images
```
- ✅ No setup required
- ✅ Works immediately
- ❌ Not scalable for production
- ❌ Requires persistent storage on server

### 2. **Cloudinary** (Recommended for Cloud)
```
STORAGE_TYPE=cloudinary
STORAGE_CLOUDINARY_NAME=xxx
STORAGE_CLOUDINARY_KEY=xxx
STORAGE_CLOUDINARY_SECRET=xxx
```
- ✅ Easiest setup
- ✅ Built-in CDN
- ✅ Free tier (10GB)
- ✅ Image optimization included
- ❌ Vendor lock-in
- ❌ Limited customization

### 3. **AWS S3**
```
STORAGE_TYPE=s3
STORAGE_S3_KEY=xxx
STORAGE_S3_SECRET=xxx
STORAGE_S3_BUCKET=your-bucket
STORAGE_S3_REGION=us-east-1
```
- ✅ Industry standard
- ✅ Scalable
- ✅ Free tier (1 year)
- ❌ More complex setup
- ❌ Requires AWS account

### 4. **Google Cloud Storage**
```
STORAGE_TYPE=gcs
STORAGE_GCS_PROJECT_ID=xxx
STORAGE_GCS_BUCKET=xxx
STORAGE_GCS_CREDENTIALS=/path/to/credentials.json
```
- ✅ Scalable
- ✅ Firebase integration
- ✅ Free tier (5GB)
- ❌ Setup complexity
- ❌ Requires GCP account

---

## 🔧 Integration with server.py

### Current Code (Before)
```python
# server.py
IMAGES_DIR = ROOT_DIR / "static" / "images"

def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
    # Save to local filesystem
    ...
```

### New Code (After)
```python
# server.py
from src.storage import StorageFactory

# Initialize storage (done once at startup)
storage = StorageFactory.create_storage()

# Use storage in your functions
async def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
    """Save image using configured storage backend"""
    url = await storage.save_image(image_base64, image_type)
    return url
```

---

## 📝 Installation Instructions

### Step 1: Copy Storage Module
Already done! The `src/storage.py` file is ready to use.

### Step 2: Update `.env` File

Copy example configuration:
```bash
cp .env.storage.example temp.txt
# Then copy the relevant section to .env
```

Or manually add to `.env`:
```
# Default (local storage)
STORAGE_TYPE=local
STORAGE_LOCAL_DIR=./static/images
```

### Step 3: Install Optional Dependencies

**For Cloudinary:**
```bash
pip install cloudinary
```

**For AWS S3:**
```bash
pip install boto3
```

**For Google Cloud Storage:**
```bash
pip install google-cloud-storage
```

### Step 4: Update server.py

Replace the `_save_image_and_get_url` function:

```python
# Old code (remove)
def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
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

# New code (add at top of file)
from src.storage import StorageFactory

# Initialize storage at startup
storage = StorageFactory.create_storage()

# New function (replace above)
async def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
    """Save image using configured storage backend"""
    try:
        url = await storage.save_image(image_base64, image_type)
        return url
    except Exception as e:
        logger.exception("Failed to save image: %s", e)
        raise HTTPException(status_code=500, detail="Failed to save image")
```

### Step 5: Update Related Functions

Any place that calls `_save_image_and_get_url`, make sure it's awaited:

```python
# Old (if not already async)
image_url = _save_image_and_get_url(image_base64, "post")

# New
image_url = await _save_image_and_get_url(image_base64, "post")
```

---

## ✅ Testing

### Test Local Storage (Default)
```bash
# Just run - should work immediately
docker-compose up -d

# Create a post with an image
# Should save to ./static/images/
```

### Test Cloudinary
```bash
# 1. Set environment
export STORAGE_TYPE=cloudinary
export STORAGE_CLOUDINARY_NAME=your_name
export STORAGE_CLOUDINARY_KEY=your_key
export STORAGE_CLOUDINARY_SECRET=your_secret

# 2. Install
pip install cloudinary

# 3. Create a post
# Should upload to Cloudinary
# Check dashboard at https://cloudinary.com/console/media_library
```

---

## 🔄 Migration Strategy

### Phase 1: Local Storage (Current)
- ✅ Default, zero setup
- Users can start immediately
- Images stored locally

### Phase 2: Add Cloud Support
- Optional cloud storage via environment variables
- No code changes if staying local
- Switch anytime by changing `.env`

### Phase 3: Migration to Production
- Use Cloudinary or S3
- Auto-scale without infrastructure
- Old images accessible via existing URLs

---

## 📊 Storage Backend Comparison

| Feature | Local | Cloudinary | AWS S3 | GCS |
|---------|-------|-----------|--------|-----|
| **Setup Time** | 0 min | 5 min | 15 min | 20 min |
| **Cost** | Free | Free (10GB) | Free (1yr) | Free (5GB) |
| **Scalability** | Limited | Unlimited | Unlimited | Unlimited |
| **CDN** | No | Yes | Optional | Yes |
| **Config** | None | 3 vars | 4 vars | 3 vars |
| **Dev Ready** | ✅ | ✅ | ✅ | ✅ |

---

## 🚀 Production Deployment

### For Docker Deployment:

**Update docker-compose.yml:**
```yaml
services:
  backend:
    environment:
      - STORAGE_TYPE=cloudinary
      - STORAGE_CLOUDINARY_NAME=${CLOUDINARY_NAME}
      - STORAGE_CLOUDINARY_KEY=${CLOUDINARY_KEY}
      - STORAGE_CLOUDINARY_SECRET=${CLOUDINARY_SECRET}
```

**Update .env.docker:**
```
CLOUDINARY_NAME=your_cloud_name
CLOUDINARY_KEY=your_api_key
CLOUDINARY_SECRET=your_api_secret
```

### Deploy:
```bash
docker-compose up -d
```

---

## ⚙️ Environment Variables Reference

```bash
# LOCAL (Default)
STORAGE_TYPE=local
STORAGE_LOCAL_DIR=./static/images

# CLOUDINARY
STORAGE_TYPE=cloudinary
STORAGE_CLOUDINARY_NAME=cloud_name_here
STORAGE_CLOUDINARY_KEY=api_key_here
STORAGE_CLOUDINARY_SECRET=api_secret_here

# AWS S3
STORAGE_TYPE=s3
STORAGE_S3_KEY=access_key_here
STORAGE_S3_SECRET=secret_key_here
STORAGE_S3_BUCKET=bucket-name
STORAGE_S3_REGION=us-east-1

# GOOGLE CLOUD STORAGE
STORAGE_TYPE=gcs
STORAGE_GCS_PROJECT_ID=project_id_here
STORAGE_GCS_BUCKET=bucket-name
STORAGE_GCS_CREDENTIALS=/path/to/credentials.json
```

---

## 🎯 Next Steps

1. ✅ Storage system is ready
2. Choose your backend (default: local)
3. Update `server.py` with new code
4. Update `.env` with credentials (if using cloud)
5. Install optional dependencies (if using cloud)
6. Test with a sample image
7. Deploy!

---

## 🆘 Troubleshooting

### "Module not found: src.storage"
- Make sure `src/storage.py` exists
- Verify Python path includes `/backend`

### "Cloudinary API error"
- Verify credentials in `.env`
- Check Cloudinary dashboard for API key

### "S3 access denied"
- Verify AWS credentials
- Check IAM permissions on S3 bucket
- Ensure bucket exists and is accessible

### Images still saving locally with cloud config
- Make sure `.env` is loaded
- Restart backend: `docker-compose restart backend`
- Check logs: `docker-compose logs backend`

---

## 📚 Resources

- Cloudinary Docs: https://cloudinary.com/documentation
- AWS S3 Docs: https://docs.aws.amazon.com/s3/
- Google Cloud Storage: https://cloud.google.com/storage/docs
- boto3 Docs: https://boto3.amazonaws.com/v1/documentation/api/latest/index.html
