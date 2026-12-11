"""
Schema changes for existing databases. `Base.metadata.create_all` only creates
missing tables, never new columns on a table that already exists, so columns
added to a model later are added here. Every step is idempotent: it runs on
each startup, and several instances may run it at once.
"""
import logging

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from core.database import engine, SessionLocal
from core.models import BlogPost
from core.slugs import assign_slug_from_title

logger = logging.getLogger(__name__)


def _add_blog_slug_column():
    with engine.begin() as conn:
        conn.execute(text("ALTER TABLE blogs ADD COLUMN IF NOT EXISTS slug VARCHAR"))
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_blogs_tenant_slug ON blogs (tenant_id, slug)"
        ))


def _backfill_blog_slugs():
    """Give every blog that has no slug one made from its title, one at a time."""
    db = SessionLocal()
    filled = 0
    try:
        for blog in db.query(BlogPost).filter(BlogPost.slug.is_(None)).order_by(BlogPost.id).all():
            try:
                assign_slug_from_title(db, blog)
                db.commit()
                filled += 1
            except IntegrityError:
                # Another instance starting at the same moment took this slug.
                db.rollback()
                logger.warning("Slug backfill skipped blog %s (slug taken concurrently)", blog.id)
    finally:
        db.close()
    if filled:
        logger.info("Backfilled slugs for %d blog(s)", filled)


def run_startup_migrations():
    _add_blog_slug_column()
    _backfill_blog_slugs()
