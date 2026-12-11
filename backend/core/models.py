from sqlalchemy import Column, Integer, String, DateTime, JSON, Text, Index
from sqlalchemy.sql import func
from core.database import Base

class BlogPost(Base):
    """
    PostgreSQL table for storing the generated JSON Blog blocks.
    Includes tenant_id for strict workspace isolation.
    """
    __tablename__ = "blogs"

    id = Column(Integer, primary_key=True, index=True)
    
    #  Multi-Tenant Security
    tenant_id = Column(String, index=True, nullable=False)
    
    #  Author Info
    author_id = Column(String, index=True, nullable=False)
    author_name = Column(String)
    
    #  Blog Content
    title = Column(String, nullable=False)
    content_blocks = Column(JSON, nullable=False)  # Stores your AI JSON Lego Blocks!
    
    #  Media & Meta
    tags = Column(JSON, default=[])
    cover_image_url = Column(String, nullable=True)
    youtube_url = Column(String, nullable=True)
    
    #  Category
    category_name = Column(String, nullable=True, index=True)

    #  Public URL path, e.g. "ai-observability-how-do-you-monitor-systems".
    # Unique per tenant (see __table_args__); set from the title on create and
    # editable by admins. Existing databases get it from core/migrations.py.
    slug = Column(String, nullable=True)

    #  Workflow Status
    # Users create 'pending' blogs. Admins approve them to 'published'.
    status = Column(String, default="pending", index=True)
    
    #  Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())

    __table_args__ = (
        Index("uq_blogs_tenant_slug", "tenant_id", "slug", unique=True),
    )


class ImageAsset(Base):
    """
    PostgreSQL table for storing generated AI Images.
    """
    __tablename__ = "images"

    id = Column(Integer, primary_key=True, index=True)
    
    # 👤 Owner Info
    owner_id = Column(String, index=True, nullable=False)
    owner_name = Column(String)
    
    #  Image Details
    image_url = Column(String, nullable=False)
    source = Column(String, default="nano")
    
    # Store the exact AI prompt used to generate the image
    meta_data = Column(JSON, default={}) 
    
    #  Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now())

class Category(Base):
    """Admin-created categories per tenant."""
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(String, index=True, nullable=False)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    created_by_id = Column(String, nullable=True)
    created_by_name = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class CategoryRequest(Base):
    """User-submitted requests for new categories, pending admin approval."""
    __tablename__ = "category_requests"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(String, index=True, nullable=False)
    requested_by_id = Column(String, nullable=False)
    requested_by_name = Column(String, nullable=True)
    name = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    status = Column(String, default="pending", index=True)  # pending / approved / rejected
    created_at = Column(DateTime(timezone=True), server_default=func.now())


class TenantAPIKey(Base):
    """
    Stores the public API keys for the headless CMS feature.
    Maps a random string key to a specific tenant.
    """
    __tablename__ = "tenant_api_keys"

    tenant_id = Column(String, primary_key=True, index=True)
    api_key = Column(String, unique=True, index=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now())