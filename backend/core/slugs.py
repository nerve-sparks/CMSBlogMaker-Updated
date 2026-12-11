"""
URL slugs for blogs: /public/blogs/ai-observability-how-do-you-monitor-systems
instead of /public/blogs/262.

A slug is unique within a tenant and is never all digits, so the public
endpoint can tell a slug from a numeric blog id by looking at it.
"""
import re
import unicodedata

from fastapi import HTTPException
from sqlalchemy.orm import Session

from core.models import BlogPost

MAX_SLUG_LENGTH = 80


def slugify(text: str) -> str:
    """'AI Observability: How Do You Monitor?' -> 'ai-observability-how-do-you-monitor'."""
    ascii_text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    if len(slug) > MAX_SLUG_LENGTH:
        cut = slug[:MAX_SLUG_LENGTH]
        # Cut at a word boundary when one is reasonably close to the limit.
        slug = cut.rsplit("-", 1)[0] if "-" in cut[MAX_SLUG_LENGTH // 2:] else cut
        slug = slug.strip("-")
    return slug


def _base_slug(title: str, blog_id: int) -> str:
    base = slugify(title)
    if not base:
        # Titles with no Latin letters or digits (e.g. Hindi) slugify to nothing.
        return f"blog-{blog_id}"
    if base.isdigit():
        return f"blog-{base}"
    return base


def unique_slug(db: Session, tenant_id: str, base: str, exclude_id: int | None = None) -> str:
    """`base`, or `base-2`, `base-3`, ... whichever is free in this tenant."""
    query = db.query(BlogPost.slug).filter(
        BlogPost.tenant_id == tenant_id,
        BlogPost.slug.like(f"{base}%"),  # slugs hold only [a-z0-9-]: no LIKE wildcards
    )
    if exclude_id is not None:
        query = query.filter(BlogPost.id != exclude_id)
    taken = {row[0] for row in query.all()}
    candidate, n = base, 2
    while candidate in taken:
        candidate = f"{base}-{n}"
        n += 1
    return candidate


def assign_slug_from_title(db: Session, blog: BlogPost) -> str:
    """Give `blog` (which must already have an id) a unique slug made from its title."""
    blog.slug = unique_slug(db, blog.tenant_id, _base_slug(blog.title, blog.id), exclude_id=blog.id)
    return blog.slug


def set_custom_slug(db: Session, blog: BlogPost, requested: str | None) -> str:
    """
    Admin-chosen slug. The input is normalised (spaces, case, punctuation), so
    'My Blog!' becomes 'my-blog'. Empty input regenerates it from the title.
    """
    if not (requested or "").strip():
        return assign_slug_from_title(db, blog)

    slug = slugify(requested)
    if not slug:
        raise HTTPException(status_code=400, detail="The URL must contain letters or numbers.")
    if slug.isdigit():
        raise HTTPException(status_code=400, detail="The URL cannot be only numbers; those are reserved for blog IDs.")

    clash = db.query(BlogPost).filter(
        BlogPost.tenant_id == blog.tenant_id,
        BlogPost.slug == slug,
        BlogPost.id != blog.id,
    ).first()
    if clash:
        raise HTTPException(status_code=409, detail=f"The URL '{slug}' is already used by \"{clash.title}\".")

    blog.slug = slug
    return slug
