"""Pagination layer for processing chunks in bounded batches."""

from __future__ import annotations

from dataclasses import dataclass

from shared.schemas.transcript import TranscriptChunk


@dataclass
class ChunkPage:
    page: int
    total_pages: int
    chunks: list[TranscriptChunk]


class ChunkPagination:
    """Paginate chunks for rate-limited API calls or worker batching."""

    def __init__(self, page_size: int = 3):
        self.page_size = max(1, page_size)

    def paginate(self, chunks: list[TranscriptChunk]) -> list[ChunkPage]:
        if not chunks:
            return []

        total_pages = (len(chunks) + self.page_size - 1) // self.page_size
        pages: list[ChunkPage] = []

        for page_num in range(total_pages):
            start = page_num * self.page_size
            end = start + self.page_size
            pages.append(
                ChunkPage(
                    page=page_num,
                    total_pages=total_pages,
                    chunks=chunks[start:end],
                )
            )
        return pages

    def iter_pages(self, chunks: list[TranscriptChunk]):
        for page in self.paginate(chunks):
            yield page
