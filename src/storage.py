"""
Image Storage Abstraction Layer
Supports multiple storage backends (local, S3, Cloudinary, GCS, etc.)
"""

import os
import base64
import uuid
import logging
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

logger = logging.getLogger("snapstudio")


class ImageStorage(ABC):
    """Abstract base class for image storage backends"""

    @abstractmethod
    async def save_image(self, image_base64: str, image_type: str = "post") -> str:
        """
        Save image and return public URL

        Args:
            image_base64: Base64 encoded image (data URI or raw base64)
            image_type: Type of image ('post', 'avatar', 'tryon')

        Returns:
            Public URL to access the image
        """
        pass


class LocalStorage(ImageStorage):
    """Store images locally on filesystem"""

    def __init__(self, images_dir: Path):
        self.images_dir = images_dir
        self.images_dir.mkdir(parents=True, exist_ok=True)
        logger.info(f"LocalStorage initialized at: {self.images_dir}")

    async def save_image(self, image_base64: str, image_type: str = "post") -> str:
        """Save image to local filesystem"""
        try:
            # Parse data URI if needed
            if image_base64.startswith("data:"):
                clean_b64 = image_base64.split(",", 1)[1]
            else:
                clean_b64 = image_base64

            image_id = str(uuid.uuid4())
            filename = f"{image_type}-{image_id}.jpg"
            filepath = self.images_dir / filename

            # Decode and save
            image_data = base64.b64decode(clean_b64)
            filepath.write_bytes(image_data)

            # Return relative URL (will be served by FastAPI)
            url = f"/images/{filename}"
            logger.info(f"Image saved locally: {url}")
            return url

        except Exception as e:
            logger.exception(f"Failed to save image to local storage: {e}")
            raise


class S3Storage(ImageStorage):
    """Store images on AWS S3"""

    def __init__(
        self,
        access_key: str,
        secret_key: str,
        bucket_name: str,
        region: str = "us-east-1",
    ):
        try:
            import boto3

            self.s3_client = boto3.client(
                "s3",
                aws_access_key_id=access_key,
                aws_secret_access_key=secret_key,
                region_name=region,
            )
            self.bucket_name = bucket_name
            self.region = region
            logger.info(f"S3Storage initialized for bucket: {bucket_name}")
        except ImportError:
            raise ImportError("boto3 is required for S3Storage. Install with: pip install boto3")

    async def save_image(self, image_base64: str, image_type: str = "post") -> str:
        """Save image to AWS S3"""
        try:
            import boto3

            # Parse data URI if needed
            if image_base64.startswith("data:"):
                clean_b64 = image_base64.split(",", 1)[1]
            else:
                clean_b64 = image_base64

            image_id = str(uuid.uuid4())
            filename = f"{image_type}-{image_id}.jpg"
            key = f"images/{filename}"

            # Decode image
            image_data = base64.b64decode(clean_b64)

            # Upload to S3
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=key,
                Body=image_data,
                ContentType="image/jpeg",
                ACL="public-read",
            )

            # Return public URL
            url = f"https://{self.bucket_name}.s3.{self.region}.amazonaws.com/{key}"
            logger.info(f"Image saved to S3: {url}")
            return url

        except Exception as e:
            logger.exception(f"Failed to save image to S3: {e}")
            raise


class CloudinaryStorage(ImageStorage):
    """Store images on Cloudinary"""

    def __init__(self, cloud_name: str, api_key: str, api_secret: str):
        try:
            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
            )
            self.uploader = cloudinary.uploader
            logger.info(f"CloudinaryStorage initialized for cloud: {cloud_name}")
        except ImportError:
            raise ImportError(
                "cloudinary is required for CloudinaryStorage. Install with: pip install cloudinary"
            )

    async def save_image(self, image_base64: str, image_type: str = "post") -> str:
        """Save image to Cloudinary"""
        try:
            # Prepare data URI
            if not image_base64.startswith("data:"):
                image_base64 = f"data:image/jpeg;base64,{image_base64}"

            # Upload to Cloudinary
            result = self.uploader.upload(
                image_base64,
                folder=f"snapstudio/{image_type}",
                resource_type="auto",
            )

            url = result["secure_url"]
            logger.info(f"Image saved to Cloudinary: {url}")
            return url

        except Exception as e:
            logger.exception(f"Failed to save image to Cloudinary: {e}")
            raise


class GCSStorage(ImageStorage):
    """Store images on Google Cloud Storage"""

    def __init__(self, project_id: str, bucket_name: str, credentials_path: Optional[str] = None):
        try:
            from google.cloud import storage

            if credentials_path:
                os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = credentials_path

            self.client = storage.Client(project=project_id)
            self.bucket = self.client.bucket(bucket_name)
            logger.info(f"GCSStorage initialized for bucket: {bucket_name}")
        except ImportError:
            raise ImportError(
                "google-cloud-storage is required for GCSStorage. Install with: pip install google-cloud-storage"
            )

    async def save_image(self, image_base64: str, image_type: str = "post") -> str:
        """Save image to Google Cloud Storage"""
        try:
            # Parse data URI if needed
            if image_base64.startswith("data:"):
                clean_b64 = image_base64.split(",", 1)[1]
            else:
                clean_b64 = image_base64

            image_id = str(uuid.uuid4())
            filename = f"{image_type}-{image_id}.jpg"
            blob_path = f"images/{filename}"

            blob = self.bucket.blob(blob_path)
            blob.upload_from_string(
                base64.b64decode(clean_b64),
                content_type="image/jpeg",
            )

            # Make public
            blob.make_public()

            url = blob.public_url
            logger.info(f"Image saved to GCS: {url}")
            return url

        except Exception as e:
            logger.exception(f"Failed to save image to GCS: {e}")
            raise


class StorageFactory:
    """Factory to create storage backend based on configuration"""

    @staticmethod
    def create_storage() -> ImageStorage:
        """
        Create storage backend based on environment variables

        Environment variables:
        - STORAGE_TYPE: 'local', 's3', 'cloudinary', 'gcs' (default: 'local')
        - STORAGE_LOCAL_DIR: Directory for local storage (default: './static/images')
        - STORAGE_S3_KEY: AWS access key
        - STORAGE_S3_SECRET: AWS secret key
        - STORAGE_S3_BUCKET: S3 bucket name
        - STORAGE_S3_REGION: AWS region (default: 'us-east-1')
        - STORAGE_CLOUDINARY_NAME: Cloudinary cloud name
        - STORAGE_CLOUDINARY_KEY: Cloudinary API key
        - STORAGE_CLOUDINARY_SECRET: Cloudinary API secret
        - STORAGE_GCS_PROJECT_ID: GCP project ID
        - STORAGE_GCS_BUCKET: GCS bucket name
        - STORAGE_GCS_CREDENTIALS: Path to GCS credentials JSON
        """

        storage_type = os.environ.get("STORAGE_TYPE", "local").lower()

        if storage_type == "s3":
            return S3Storage(
                access_key=os.environ.get("STORAGE_S3_KEY", ""),
                secret_key=os.environ.get("STORAGE_S3_SECRET", ""),
                bucket_name=os.environ.get("STORAGE_S3_BUCKET", ""),
                region=os.environ.get("STORAGE_S3_REGION", "us-east-1"),
            )

        elif storage_type == "cloudinary":
            return CloudinaryStorage(
                cloud_name=os.environ.get("STORAGE_CLOUDINARY_NAME", ""),
                api_key=os.environ.get("STORAGE_CLOUDINARY_KEY", ""),
                api_secret=os.environ.get("STORAGE_CLOUDINARY_SECRET", ""),
            )

        elif storage_type == "gcs":
            return GCSStorage(
                project_id=os.environ.get("STORAGE_GCS_PROJECT_ID", ""),
                bucket_name=os.environ.get("STORAGE_GCS_BUCKET", ""),
                credentials_path=os.environ.get("STORAGE_GCS_CREDENTIALS"),
            )

        else:  # Default to local
            images_dir = Path(os.environ.get("STORAGE_LOCAL_DIR", "./static/images"))
            return LocalStorage(images_dir)
