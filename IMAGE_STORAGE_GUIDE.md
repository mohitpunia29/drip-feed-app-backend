# Image Storage Guide - Current & Migration Options

## 📁 Current Storage Setup

### **Location**
```
/Users/mohitpunia/Services/drip-feed-app-backend/static/images/
```

### **How It Works**
```python
# File: server.py

# Line 27-28: Images directory
IMAGES_DIR = ROOT_DIR / "static" / "images"
IMAGES_DIR.mkdir(parents=True, exist_ok=True)

# Line 243-255: Save function
def _save_image_and_get_url(image_base64: str, image_type: str = "post") -> str:
    """Save base64 image to disk and return URL"""
    _, clean_b64 = _parse_data_url(image_base64)
    image_id = str(uuid.uuid4())
    filename = f"{image_type}-{image_id}.jpg"
    filepath = IMAGES_DIR / filename
    image_data = base64.b64decode(clean_b64)
    filepath.write_bytes(image_data)
    return f"/images/{filename}"  # Relative URL

# Line 848: Serving images
app.mount("/images", StaticFiles(directory=IMAGES_DIR), name="images")
```

### **Used For**
- ✅ Post images (outfit photos)
- ✅ Avatar images (user profile pictures)
- ✅ Try-on generated images

---

## ☁️ Online Storage Options

### **Option 1: AWS S3 (Recommended for Production)**

**Pros:**
- ✅ Highly scalable and reliable
- ✅ CDN integration available (CloudFront)
- ✅ Free tier available
- ✅ Industry standard

**Cons:**
- ❌ Requires AWS account
- ❌ Pricing model (pay per use)
- ❌ Setup complexity

**Cost:** ~$0.023 per GB stored, ~$0.0007 per 10K requests

---

### **Option 2: Google Cloud Storage**

**Pros:**
- ✅ Seamless Firebase integration
- ✅ Pay-as-you-go pricing
- ✅ Free tier (5GB)

**Cons:**
- ❌ Google account required
- ❌ Learning curve

**Cost:** ~$0.020 per GB stored

---

### **Option 3: Cloudinary (Easiest)**

**Pros:**
- ✅ Easiest to set up
- ✅ Built-in image optimization
- ✅ Free tier (10GB)
- ✅ Automatic CDN
- ✅ Image transformations included

**Cons:**
- ❌ Less control over data
- ❌ Pricing increases with usage

**Cost:** Free up to 10GB, then ~$99/month for Pro

---

### **Option 4: Firebase Storage**

**Pros:**
- ✅ Integrated with Firebase ecosystem
- ✅ Simple SDK
- ✅ Real-time database support
- ✅ Free tier (1GB)

**Cons:**
- ❌ Firebase-specific
- ❌ Less flexible

**Cost:** ~$0.018 per GB

---

### **Option 5: Digital Ocean Spaces**

**Pros:**
- ✅ Simple S3-compatible API
- ✅ Affordable fixed pricing
- ✅ Included CDN
- ✅ Good for startups

**Cons:**
- ❌ Smaller provider
- ❌ Less ecosystem

**Cost:** $5/month for 250GB + $0.02/GB overage

---

## 🔧 Implementation Examples

### **Example 1: AWS S3**

```python
import boto3
from botocore.exceptions import ClientError

# Configure
s3_client = boto3.client(
    's3',
    aws_access_key_id=os.environ['AWS_ACCESS_KEY'],
    aws_secret_access_key=os.environ['AWS_SECRET_KEY'],
    region_name='us-east-1'
)

async def save_image_to_s3(image_base64: str, image_type: str = "post") -> str:
    """Save base64 image to AWS S3 and return URL"""
    try:
        _, clean_b64 = _parse_data_url(image_base64)
        image_id = str(uuid.uuid4())
        filename = f"{image_type}-{image_id}.jpg"
        
        # Decode base64
        image_data = base64.b64decode(clean_b64)
        
        # Upload to S3
        s3_client.put_object(
            Bucket='your-bucket-name',
            Key=f'images/{filename}',
            Body=image_data,
            ContentType='image/jpeg',
            ACL='public-read'  # Make publicly readable
        )
        
        # Return public URL
        return f"https://your-bucket-name.s3.amazonaws.com/images/{filename}"
    except ClientError as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload: {e}")
```

### **Example 2: Cloudinary (Simplest)**

```python
import cloudinary
import cloudinary.uploader

# Configure
cloudinary.config(
    cloud_name=os.environ['CLOUDINARY_CLOUD_NAME'],
    api_key=os.environ['CLOUDINARY_API_KEY'],
    api_secret=os.environ['CLOUDINARY_API_SECRET']
)

async def save_image_to_cloudinary(image_base64: str, image_type: str = "post") -> str:
    """Upload image to Cloudinary"""
    try:
        # Upload with folder organization
        result = cloudinary.uploader.upload(
            f"data:image/jpeg;base64,{image_base64}",
            folder=f"snapstudio/{image_type}",
            resource_type="auto"
        )
        return result['secure_url']
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload: {e}")
```

### **Example 3: Google Cloud Storage**

```python
from google.cloud import storage

# Configure
storage_client = storage.Client(project=os.environ['GCP_PROJECT_ID'])
bucket = storage_client.bucket(os.environ['GCP_BUCKET_NAME'])

async def save_image_to_gcs(image_base64: str, image_type: str = "post") -> str:
    """Upload image to Google Cloud Storage"""
    try:
        _, clean_b64 = _parse_data_url(image_base64)
        image_id = str(uuid.uuid4())
        filename = f"{image_type}-{image_id}.jpg"
        
        blob = bucket.blob(f"images/{filename}")
        blob.upload_from_string(
            base64.b64decode(clean_b64),
            content_type='image/jpeg'
        )
        
        return f"https://storage.googleapis.com/{bucket.name}/images/{filename}"
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to upload: {e}")
```

---

## 📝 Migration Steps

### **Step 1: Choose Your Provider**
Recommend: **Cloudinary** (easiest) or **AWS S3** (production-grade)

### **Step 2: Install Required Package**
```bash
# AWS S3
pip install boto3

# Cloudinary
pip install cloudinary

# Google Cloud
pip install google-cloud-storage

# Firebase
pip install firebase-admin
```

### **Step 3: Set Environment Variables**
```bash
# Create/update .env file
AWS_ACCESS_KEY=your_key
AWS_SECRET_KEY=your_secret
# OR
CLOUDINARY_CLOUD_NAME=your_cloud
CLOUDINARY_API_KEY=your_key
CLOUDINARY_API_SECRET=your_secret
```

### **Step 4: Update `_save_image_and_get_url` Function**
Replace the local file saving with cloud upload

### **Step 5: Update Mongo DB**
Images stored in DB reference URLs like:
- Before: `/images/post-123.jpg`
- After: `https://s3.amazonaws.com/bucket/images/post-123.jpg`

No DB schema changes needed - just URLs change

### **Step 6: Delete Local Storage**
Once migrated, remove `static/images/` directory and the StaticFiles mount

---

## 🎯 Recommendation for Your Project

### **Short Term (Development)**
**Use:** Cloudinary Free Tier
- ✅ Free (10GB)
- ✅ Easiest setup (2-3 lines of code)
- ✅ Built-in CDN
- ✅ No infrastructure needed

### **Production/Long Term**
**Use:** AWS S3 or Digital Ocean Spaces
- ✅ More cost-effective at scale
- ✅ Better control
- ✅ Professional infrastructure
- ✅ Better for 1000+ users

---

## 📊 Comparison Table

| Feature | Local | Cloudinary | AWS S3 | GCS | DO Spaces |
|---------|-------|-----------|--------|-----|-----------|
| **Setup** | ⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐ | ⭐⭐⭐ | ⭐⭐⭐⭐ |
| **Free Tier** | ✅ | ✅ (10GB) | ✅ (1yr) | ✅ (5GB) | ❌ |
| **Scalability** | ⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐⭐ | ⭐⭐⭐⭐ |
| **Pricing** | Free | $99+/mo | Pay/use | Pay/use | $5/mo |
| **CDN** | ❌ | ✅ Built-in | ✅ CloudFront | ✅ Built-in | ✅ Built-in |
| **Image Optimization** | ❌ | ✅ | ❌ | ❌ | ❌ |

---

## 🚀 Next Steps

1. **Choose** your preferred provider
2. **Create account** and get credentials
3. **Install** required package
4. **Test** upload with sample image
5. **Update** `_save_image_and_get_url` function
6. **Deploy** and verify

Would you like me to implement the migration to a specific provider?
