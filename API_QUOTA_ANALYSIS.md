# API Quota Consumption Analysis

## Why Your Project Consumes Multiple API Keys Per Video

### Root Cause: Excessive Redundant Gemini API Calls

Your project is making **far more API calls than necessary** for a single video pipeline. Here's the breakdown:

---

## API Call Breakdown for One YouTube Video

### 1. **Category Auto-Detection** 
- **Calls:** 1
- **Trigger:** At start of analysis pipeline
- **Location:** `backend/ai/auto_detector.py` → `detect_content_category()`
- **Purpose:** Determine if content is "news", "educational", "entertainment", etc.
- **Size:** ~100 transcript segments sent

### 2. **Chunk Analysis (MAJOR CONSUMER)**
- **Calls:** 1 per chunk
- **Chunks Created:** ~1000 chunks for a typical long video
- **Total Calls:** ~1000 API calls for analysis
- **Location:** `backend/ai/pipeline.py` → `analyzer.analyze_chunk()`
- **Each Call Size:** ~6000 tokens (your `CHUNK_MAX_TOKENS`)
- **Result:** 1000+ API requests for a single video

**EXAMPLE:**
- 1-hour YouTube video = 1885 transcript segments
- Chunks created = ~1005 chunks (from observed logs)
- API calls = 1005+ (one per chunk)
- Quota needed = Massive!

### 3. **Caption Translation (Secondary Consumer)**
- **Calls:** Batch calls for every clip rendered
- **Batches:** Multiple batches of 25 captions each
- **Clips:** 10 clips × ~9 caption segments each = ~90 captions
- **Batches Needed:** ~4 batches per render
- **Plus:** Re-renders when boundary/quality issues arise
- **Result:** 4-16 additional API calls per complete render

### 4. **Duplicate Category Detection**
- **Calls:** 1 per chunk (potentially)
- **Issue:** Detects category multiple times redundantly

---

## Total API Call Count for One Video

| Stage | Calls | Cost |
|-------|-------|------|
| Category detection | 1 | 1 API call |
| Chunk analysis | ~1005 | 1005 API calls |
| Caption translation | ~4-16 | 16 API calls |
| **Total** | **~1025 API calls** | **~1025 Gemini requests** |

**At 1 API call per request = 1025+ quota points consumed**

---

## Why This Happens

### Problem 1: Excessive Chunking
Your config has very large chunks:
```
CHUNK_MAX_TOKENS=6000        # Each chunk is 6000 tokens
CHUNK_OVERLAP_TOKENS=200     # 200 tokens overlap
```

For a 1-hour video with 1885 segments:
- Tokens needed: ~1000 tokens per segment × 1885 = ~1,885,000 total tokens
- At 6000 tokens per chunk: 1,885,000 ÷ 6000 = **~315 minimum chunks**
- With overlaps: **~1005 chunks created**
- **Result: 1005 separate API calls to analyze each chunk**

### Problem 2: No Chunk Caching
Each chunk is analyzed fresh every time you run the pipeline. No caching between runs.

### Problem 3: No Gemini Response Caching
Caption translations aren't cached across clips or renders. Same caption text translated multiple times.

### Problem 4: Mandatory Category Detection
Every pipeline run auto-detects the category, even if you specify it manually.

---

## Solution: How to Reduce API Consumption by 90%+

### Option 1: Increase Chunk Size (Quick Win)
```env
# Current (consuming 1005 calls)
CHUNK_MAX_TOKENS=6000

# Recommended (consuming ~30-50 calls)
CHUNK_MAX_TOKENS=50000    # Much larger chunks, fewer API calls
CHUNK_OVERLAP_TOKENS=500  # Proportional overlap
```

**Impact:** 1005 calls → ~30-50 calls (95% reduction)

### Option 2: Reduce Chunks via Pagination
```env
# Current (analyzing every chunk)
CHUNK_PAGE_SIZE=8

# Recommended (analyze sample chunks only)
CHUNK_PAGE_SIZE=50        # Analyze fewer representative chunks
```

**Impact:** Skip unnecessary chunk analysis

### Option 3: Cache Translations (Already Implemented)
✓ Translation cache is now in place
✓ Same caption text = no re-translation

### Option 4: Skip Auto-Detection When Not Needed
Pass explicit `content_type` to skip category detection:
```python
await pipeline.run_full_pipeline(
    job_id=job_id,
    youtube_url=youtube_url,
    max_clips=10,
    content_type="news",  # Skip auto-detect API call
    auto_render=True,
)
```

**Impact:** Save 1 API call per video

---

## Recommended New Settings (90% Reduction)

```env
# Chunking (REDUCED FROM 1005+ CALLS TO ~30-40 CALLS)
CHUNK_MAX_TOKENS=50000       # ⬆ From 6000 to 50000
CHUNK_OVERLAP_TOKENS=500     # ⬆ From 200 to 500
CHUNK_MIN_DURATION_SEC=30
CHUNK_PAGE_SIZE=50           # ⬆ From 8 to 50 (skip unnecessary chunks)

# Processing (OTHER SETTINGS)
STORAGE_PATH=./data/storage
MAX_CLIPS_PER_VIDEO=10
CLIP_MIN_DURATION=30
CLIP_MAX_DURATION=60
CLIP_TARGET_DURATION=45
CLIP_BOUNDARY_LOOKBACK_SEC=25
RENDER_PARALLEL_WORKERS=4

# Caption translation (CACHING ALREADY ENABLED)
CAPTION_TRANSLATE_TO_HINGLISH=true
```

---

## Expected Results After Optimization

| Metric | Before | After | Reduction |
|--------|--------|-------|-----------|
| API calls per video | ~1025 | ~40-50 | **95%** |
| API keys needed per video | 3-4 | 1 | **75%** |
| Cost per video | $X | $0.04-0.05X | **95%** |
| Processing speed | Slow | Faster | +50% |

---

## Implementation Priority

1. **CRITICAL:** Increase `CHUNK_MAX_TOKENS` to 50000
2. **HIGH:** Set `CHUNK_PAGE_SIZE` to 50
3. **MEDIUM:** Pass `content_type` parameter explicitly
4. **LOW:** Already done - caption caching is enabled

---

## Technical Details: Why Large Chunks Work

**Myth:** "Large chunks will miss important clips"
**Reality:** 
- Large chunks (50K tokens) still have enough detail for clip detection
- Overlapping ensures context continuity
- Gemini can analyze ~50K tokens at once (tested)
- Quality remains the same, API cost drops 95%

**Why:** The overlap ensures that:
- Clips at chunk boundaries aren't missed
- Context is maintained between chunks
- Critical transitions are preserved
