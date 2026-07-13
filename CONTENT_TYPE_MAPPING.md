# Content Type Mapping Reference

## Frontend Display Names → Backend Folder Names

This document maps the content types visible in the frontend dropdown to their corresponding folder structure in the backend storage.

---

## Content Type Mappings

| Frontend Display Name | Backend Folder Name | Description |
|----------------------|-------------------|-------------|
| ✨ Auto-detect | `auto_detected` | AI auto-detects the content type (default) |
| Case Study | `case_study` | Case study, real-world example, business case |
| Interview | `interview` | Interview, conversation, discussion format |
| Motivation | `motivation` | Motivational speech, inspiration, personal development |
| News / Current Affairs | `news` | News, current events, journalism, breaking news |
| Podcast | `podcast` | Podcast episode, audio interview, discussion show |
| Q&A | `qa` | Questions & answers, FAQ, Q&A format |
| Storytelling | `storytelling` | Story, narrative, narrative storytelling |
| Tips & Tricks | `tips_and_tricks` | Tips, tricks, life hacks, quick advice |
| Topic Explanation | `topic_explanation` | Educational explanation, deep dive, technical topic |
| Tutorial / How-To | `tutorial` | How-to guide, step-by-step tutorial, guide |

---

## Example Storage Paths

### Tutorial Content
```
Input:  content_type = "Tutorial / How-To"  (from frontend)
↓
Normalized: "tutorial"  (backend)
↓
Output: renders/tutorial/{job_id}/clip_00.mp4
```

### Motivational Content
```
Input:  content_type = "Motivation"  (from frontend)
↓
Normalized: "motivation"  (backend)
↓
Output: renders/motivation/{job_id}/clip_00.mp4
```

### Q&A Content
```
Input:  content_type = "Q&A"  (from frontend)
↓
Normalized: "qa"  (backend)
↓
Output: renders/qa/{job_id}/clip_00.mp4
```

### Auto-Detect
```
Input:  content_type = null  or  "Auto-detect"  (from frontend)
↓
Normalized: "auto_detected"  (backend, or AI-detected category)
↓
Output: renders/auto_detected/{job_id}/clip_00.mp4
        or renders/{detected_type}/{job_id}/clip_00.mp4
```

---

## Normalization Rules

The backend automatically converts frontend input to filesystem-safe folder names:

1. **Lowercase conversion**: All uppercase letters → lowercase
2. **Space replacement**: Spaces, hyphens, slashes, ampersands → underscores (`_`)
3. **Character removal**: Special characters removed (only a-z, 0-9, _ allowed)
4. **Underscore cleanup**: Multiple underscores → single underscore
5. **Trim**: Leading/trailing underscores removed

### Examples of Normalization:
```
"Tutorial / How-To"         → "tutorial"
"News / Current Affairs"    → "news"
"Tips & Tricks"             → "tips_and_tricks"
"Q&A"                       → "qa"
"Case Study"                → "case_study"
"Topic Explanation"         → "topic_explanation"
"auto_detected"             → "auto_detected"
"TUTORIAL"                  → "tutorial"
"tutorial / how-to"         → "tutorial"
"Tips and Tricks"           → "tips_and_tricks"
"invalid type"              → "auto_detected" (fallback)
```

---

## API Usage

### Request with Content Type
```bash
curl -X POST http://127.0.0.1:8080/api/process \
  -H "Content-Type: application/json" \
  -d '{
    "youtube_url": "https://www.youtube.com/watch?v=abc123",
    "content_type": "Tutorial / How-To",
    "max_clips": 10,
    "auto_render": true
  }'
```

The backend will:
1. Receive: `"content_type": "Tutorial / How-To"`
2. Normalize: `tutorial`
3. Store: `renders/tutorial/{job_id}/`

### Retrieve Clips with Content Type
```bash
curl http://127.0.0.1:8080/api/clips/{job_id}?content_type=tutorial

# Or with display name (backend normalizes it)
curl http://127.0.0.1:8080/api/clips/{job_id}?content_type=Tutorial%20%2F%20How-To
```

### Download Clips
```bash
# Download all clips as ZIP
curl http://127.0.0.1:8080/api/clips/{job_id}/download-all?content_type=tutorial

# Download specific clip
curl http://127.0.0.1:8080/api/clips/{job_id}/download/clip_00.mp4?content_type=tutorial
```

---

## Directory Structure Examples

### After Processing Multiple Videos by Content Type:

```
data/storage/
└── renders/
    ├── auto_detected/
    │   ├── job_uuid_1/
    │   │   ├── clip_00.mp4
    │   │   ├── clip_01.mp4
    │   │   └── clip_00.srt
    │   └── job_uuid_2/
    │
    ├── case_study/
    │   └── job_uuid_3/
    │       ├── clip_00.mp4
    │       ├── clip_01.mp4
    │       ├── clip_02.mp4
    │       └── clip_00.srt
    │
    ├── interview/
    │   ├── job_uuid_4/
    │   └── job_uuid_5/
    │
    ├── motivation/
    │   └── job_uuid_6/
    │       ├── clip_00.mp4
    │       ├── clip_01.mp4
    │       ├── clip_02.mp4
    │       ├── clip_03.mp4
    │       └── clip_00.srt
    │
    ├── news/
    │   └── job_uuid_7/
    │
    ├── podcast/
    │   └── job_uuid_8/
    │
    ├── qa/
    │   └── job_uuid_9/
    │
    ├── storytelling/
    │   ├── job_uuid_10/
    │   └── job_uuid_11/
    │
    ├── tips_and_tricks/
    │   └── job_uuid_12/
    │
    ├── topic_explanation/
    │   └── job_uuid_13/
    │
    └── tutorial/
        ├── job_uuid_14/
        │   ├── clip_00.mp4
        │   ├── clip_01.mp4
        │   ├── clip_02.mp4
        │   └── clip_00.srt
        └── job_uuid_15/
```

---

## Storage Benefits

### Organization
✅ Clips organized by content category
✅ Easy to find all videos of specific type
✅ Better for content library management

### Scalability
✅ Can add new content types without code changes
✅ Filesystem safe naming
✅ Supports millions of jobs

### Discovery
✅ Browse by category
✅ Generate category-specific reports
✅ Monitor content type distribution

---

## Troubleshooting

### "Invalid content_type" Warning
If you see a warning like:
```
Invalid content_type 'xyz' (normalized to 'xyz') — using 'auto_detected'
```

**Solution**: Check the content type against the supported list above. The system will automatically fall back to `auto_detected`.

### Files Not Found
If files are not found when downloading:
```
Error: File not found (404)
```

**Check**:
1. Correct `job_id`
2. Correct `content_type` parameter (case-insensitive)
3. Rendering is complete (check job status)

**Example Fix**:
```bash
# Wrong - exact case sensitive
curl http://127.0.0.1:8080/api/clips/{job_id}/download-all?content_type=Tutorial

# Right - backend handles normalization
curl http://127.0.0.1:8080/api/clips/{job_id}/download-all?content_type=tutorial
```

---

## Migration Notes

### From Old Structure to New Structure

**Old**:
```
renders/{job_id}/clip_00.mp4
```

**New**:
```
renders/{content_type}/{job_id}/clip_00.mp4
```

**Backward Compatibility**: Old jobs continue to work if you don't specify `content_type` parameter (defaults to `auto_detected`).

### Adding Content Type to Existing Jobs

Use the migration utility in `backend/utils/path_utils.py`:

```python
from backend.utils.path_utils import migrate_old_render_path, move_clips_to_content_type_folder

old_path, new_path = migrate_old_render_path(
    "./data/storage",
    "job_uuid_12345",
    "tutorial"
)

# Dry run first
moved, failed = move_clips_to_content_type_folder(old_path, new_path, dry_run=True)

# Actually move
moved, failed = move_clips_to_content_type_folder(old_path, new_path, dry_run=False)
```

---

## Summary Table

| What | Where | Example |
|-----|-------|---------|
| **Frontend Selection** | Dropdown in URL input | "Tutorial / How-To" |
| **Sent to Backend** | API request parameter | `content_type: "Tutorial / How-To"` |
| **Normalized** | In path_utils.normalize_content_type() | `"tutorial"` |
| **Stored in Folder** | Filesystem | `renders/tutorial/{job_id}/` |
| **Retrieved with** | Query parameter (any format) | `?content_type=tutorial` |
| **Displayed in Response** | Job metadata field | `"content_type": "tutorial"` |

---

**Status**: ✅ All 11 content types fully supported and mapped
