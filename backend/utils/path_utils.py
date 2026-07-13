"""Content-type aware path utilities for organizing rendered clips by category."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Tuple

logger = logging.getLogger(__name__)

# Supported content types (must be lowercase, filesystem-safe)
# Maps display names to filesystem-safe folder names
SUPPORTED_CONTENT_TYPES = {
    "auto_detected",
    "case_study",
    "interview",
    "motivation",
    "news",
    "podcast",
    "qa",
    "storytelling",
    "tips_and_tricks",
    "topic_explanation",
    "tutorial",
}

# Display name to folder name mapping for user-friendly labels
CONTENT_TYPE_DISPLAY_NAMES = {
    "auto_detected": "Auto-detect",
    "case_study": "Case Study",
    "interview": "Interview",
    "motivation": "Motivation",
    "news": "News / Current Affairs",
    "podcast": "Podcast",
    "qa": "Q&A",
    "storytelling": "Storytelling",
    "tips_and_tricks": "Tips & Tricks",
    "topic_explanation": "Topic Explanation",
    "tutorial": "Tutorial / How-To-Use",
}


def normalize_content_type(content_type: str | None) -> str:
    """
    Normalize content_type to lowercase, filesystem-safe format.
    Maps display names to folder-safe names.
    
    Args:
        content_type: Raw content type string (may have mixed case, spaces, special chars)
        
    Returns:
        Normalized content type (lowercase, filesystem-safe, or "auto_detected" if invalid)
        
    Examples:
        normalize_content_type("Tutorial / How-To") → "tutorial"
        normalize_content_type("News / Current Affairs") → "news"
        normalize_content_type("Tips & Tricks") → "tips_and_tricks"
        normalize_content_type("case_study") → "case_study"
        normalize_content_type("invalid") → "auto_detected"
        normalize_content_type(None) → "auto_detected"
    """
    if not content_type:
        return "auto_detected"
    
    # Convert to lowercase and strip whitespace
    normalized = content_type.strip().lower()
    
    # Replace spaces, hyphens, slashes, ampersands with underscores
    normalized = re.sub(r"[\s\-/&]+", "_", normalized)
    
    # Remove any remaining non-alphanumeric characters except underscores
    normalized = re.sub(r"[^a-z0-9_]", "", normalized)
    
    # Clean up multiple underscores
    normalized = re.sub(r"_+", "_", normalized)
    
    # Remove leading/trailing underscores
    normalized = normalized.strip("_")
    
    # Validate against supported types
    if normalized in SUPPORTED_CONTENT_TYPES:
        logger.debug("Content type normalized: %r → %r", content_type, normalized)
        return normalized
    
    # Handle partial matches or aliases
    # E.g., "motivation" → "motivation" (already correct)
    # E.g., "motivational" → "motivation"
    partial_matches = [ct for ct in SUPPORTED_CONTENT_TYPES if normalized.startswith(ct) or ct.startswith(normalized)]
    if partial_matches:
        matched = partial_matches[0]
        logger.debug("Content type partial match: %r → %r", content_type, matched)
        return matched
    
    logger.warning(
        "Invalid content_type %r (normalized to %r) — using 'auto_detected'",
        content_type,
        normalized,
    )
    return "auto_detected"


def get_render_path(
    storage_base: Path | str,
    content_type: str | None,
    job_id: str,
) -> Path:
    """
    Get the render directory path for a job with content-type organization.
    
    Args:
        storage_base: Base storage path (e.g., ./data/storage)
        content_type: Content type string (auto_detected, educational, etc.)
        job_id: Job UUID
        
    Returns:
        Full render path: {storage_base}/renders/{content_type}/{job_id}/
        
    Example:
        >>> get_render_path("./data/storage", "educational", "abc123")
        Path('./data/storage/renders/educational/abc123')
    """
    storage_base = Path(storage_base) if isinstance(storage_base, str) else storage_base
    normalized_type = normalize_content_type(content_type)
    return storage_base / "renders" / normalized_type / job_id


def get_clip_file_path(
    storage_base: Path | str,
    content_type: str | None,
    job_id: str,
    clip_index: int,
    file_type: str = "mp4",
) -> Path:
    """
    Get the full path to a rendered clip file.
    
    Args:
        storage_base: Base storage path
        content_type: Content type
        job_id: Job UUID
        clip_index: Zero-padded clip index (0, 1, 2, ...)
        file_type: File extension (mp4, srt, ass)
        
    Returns:
        Full file path: {render_path}/clip_{index:02d}.{file_type}
        
    Example:
        >>> get_clip_file_path("./data/storage", "tutorial", "xyz789", 0, "mp4")
        Path('./data/storage/renders/tutorial/xyz789/clip_00.mp4')
    """
    render_path = get_render_path(storage_base, content_type, job_id)
    filename = f"clip_{clip_index:02d}.{file_type}"
    return render_path / filename


def get_all_clip_paths(
    storage_base: Path | str,
    content_type: str | None,
    job_id: str,
    file_type: str = "mp4",
) -> list[Path]:
    """
    Get all rendered clip files for a job.
    
    Args:
        storage_base: Base storage path
        content_type: Content type
        job_id: Job UUID
        file_type: File extension filter (mp4, srt, ass, *)
        
    Returns:
        List of Path objects matching pattern {render_path}/clip_*.{file_type}
    """
    render_path = get_render_path(storage_base, content_type, job_id)
    
    if not render_path.exists():
        logger.debug("Render path does not exist: %s", render_path)
        return []
    
    pattern = f"clip_*.{file_type}" if file_type != "*" else "clip_*"
    files = sorted(render_path.glob(pattern))
    logger.debug("Found %d %s files in %s", len(files), file_type, render_path)
    return files


def migrate_old_render_path(
    storage_base: Path | str,
    job_id: str,
    content_type: str | None = None,
) -> Tuple[Path, Path]:
    """
    Get both old and new render paths for potential migration of existing files.
    
    Args:
        storage_base: Base storage path
        job_id: Job UUID
        content_type: New content type
        
    Returns:
        Tuple of (old_path, new_path)
        old_path: {storage}/renders/{job_id}/ (legacy)
        new_path: {storage}/renders/{content_type}/{job_id}/ (new)
        
    Example:
        >>> old, new = migrate_old_render_path("./data/storage", "abc123", "educational")
        >>> old
        Path('./data/storage/renders/abc123')
        >>> new
        Path('./data/storage/renders/educational/abc123')
    """
    storage_base = Path(storage_base) if isinstance(storage_base, str) else storage_base
    old_path = storage_base / "renders" / job_id
    new_path = get_render_path(storage_base, content_type, job_id)
    return old_path, new_path


def move_clips_to_content_type_folder(
    old_path: Path,
    new_path: Path,
    dry_run: bool = False,
) -> Tuple[int, int]:
    """
    Migrate rendered clips from old structure to new content-type structure.
    
    Args:
        old_path: Legacy render directory {storage}/renders/{job_id}/
        new_path: New render directory {storage}/renders/{content_type}/{job_id}/
        dry_run: If True, only report what would be moved (don't actually move)
        
    Returns:
        Tuple of (files_moved, files_failed)
        
    Example:
        >>> old = Path("./data/storage/renders/abc123")
        >>> new = Path("./data/storage/renders/educational/abc123")
        >>> moved, failed = move_clips_to_content_type_folder(old, new, dry_run=False)
    """
    if not old_path.exists():
        logger.info("Old render path does not exist: %s (no migration needed)", old_path)
        return 0, 0
    
    if old_path == new_path:
        logger.debug("Old and new paths are identical — no migration needed")
        return 0, 0
    
    # Create parent directory for new path
    new_path.parent.mkdir(parents=True, exist_ok=True)
    
    files_moved = 0
    files_failed = 0
    
    # Migrate all files from old to new location
    for file_path in old_path.glob("*"):
        if not file_path.is_file():
            continue
        
        new_file_path = new_path / file_path.name
        
        if dry_run:
            logger.info("[DRY RUN] Would move: %s → %s", file_path, new_file_path)
            files_moved += 1
        else:
            try:
                file_path.rename(new_file_path)
                logger.debug("Migrated: %s → %s", file_path, new_file_path)
                files_moved += 1
            except Exception as e:
                logger.error("Failed to migrate %s: %s", file_path, e)
                files_failed += 1
    
    # Remove old directory if empty
    if not dry_run:
        try:
            if old_path.exists() and not list(old_path.iterdir()):
                old_path.rmdir()
                logger.info("Removed empty old render directory: %s", old_path)
        except Exception as e:
            logger.warning("Could not remove old directory: %s", e)
    
    return files_moved, files_failed


def list_all_renders_by_content_type(
    storage_base: Path | str,
) -> dict[str, list[dict]]:
    """
    List all rendered jobs organized by content type.
    
    Args:
        storage_base: Base storage path
        
    Returns:
        Dictionary: {content_type: [{job_id, clip_count, file_size}, ...]}
        
    Example:
        >>> renders = list_all_renders_by_content_type("./data/storage")
        >>> renders["educational"]
        [
            {"job_id": "abc123", "clip_count": 5, "file_size_mb": 145.2},
            ...
        ]
    """
    storage_base = Path(storage_base) if isinstance(storage_base, str) else storage_base
    renders_dir = storage_base / "renders"
    
    result = {}
    
    if not renders_dir.exists():
        return result
    
    # Iterate through content-type folders
    for content_type_dir in sorted(renders_dir.iterdir()):
        if not content_type_dir.is_dir():
            continue
        
        content_type = content_type_dir.name
        result[content_type] = []
        
        # Iterate through job folders within each content type
        for job_dir in sorted(content_type_dir.iterdir()):
            if not job_dir.is_dir():
                continue
            
            job_id = job_dir.name
            clips = list(job_dir.glob("clip_*.mp4"))
            
            # Calculate total size
            total_size = sum(f.stat().st_size for f in clips)
            total_size_mb = total_size / (1024 * 1024)
            
            result[content_type].append({
                "job_id": job_id,
                "clip_count": len(clips),
                "file_size_mb": round(total_size_mb, 2),
            })
    
    return result


def cleanup_render_directory(
    storage_base: Path | str,
    job_id: str,
    content_type: str | None = None,
) -> int:
    """
    Remove all rendered clips for a specific job.
    
    Args:
        storage_base: Base storage path
        job_id: Job UUID
        content_type: Content type (required for new structure)
        
    Returns:
        Number of files deleted
    """
    render_path = get_render_path(storage_base, content_type, job_id)
    
    if not render_path.exists():
        logger.debug("Render path does not exist: %s", render_path)
        return 0
    
    deleted = 0
    try:
        for file_path in render_path.glob("*"):
            if file_path.is_file():
                file_path.unlink()
                deleted += 1
        
        # Remove the job directory if empty
        render_path.rmdir()
        logger.info("Deleted render directory: %s (%d files)", render_path, deleted)
    except Exception as e:
        logger.error("Error cleaning up render directory %s: %s", render_path, e)
    
    return deleted
