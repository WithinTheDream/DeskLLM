"""Deterministic boundary-aware text chunker preserving page and section metadata."""

from __future__ import annotations

import re

from app.schemas.rag import ChunkingConfig, DocumentChunk, ExtractedSection

SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")


class TextChunker:
    """Splits extracted document sections into overlapping chunks without breaking words."""

    def __init__(self, config: ChunkingConfig | None = None) -> None:
        self.config = config or ChunkingConfig()
        if self.config.chunk_overlap >= self.config.chunk_size:
            raise ValueError("chunk_overlap must be strictly smaller than chunk_size.")

    def _split_long_unit(self, text: str) -> list[str]:
        """Split a paragraph or sentence exceeding chunk_size on word boundaries."""
        max_len = self.config.chunk_size
        if len(text) <= max_len:
            return [text]

        words = text.split()
        pieces: list[str] = []
        current: list[str] = []
        current_len = 0

        for word in words:
            added = len(word) + (1 if current else 0)
            if current and current_len + added > max_len:
                pieces.append(" ".join(current))
                current = [word]
                current_len = len(word)
            else:
                current.append(word)
                current_len += added

        if current:
            pieces.append(" ".join(current))
        return pieces

    def _split_section_text(self, text: str) -> list[str]:
        """Split a section into semantic units (paragraphs -> sentences -> word groups) with overlap."""
        max_len = self.config.chunk_size
        overlap = self.config.chunk_overlap

        # 1. Break into atomic units <= chunk_size
        units: list[str] = []
        for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
            if len(para) <= max_len:
                units.append(para)
            else:
                for sent in [s.strip() for s in SENTENCE_SPLIT_RE.split(para) if s.strip()]:
                    units.extend(self._split_long_unit(sent))

        # 2. Greedily pack units into chunks, carrying tail overlap cleanly
        chunks: list[str] = []
        current_units: list[str] = []
        current_len = 0

        for unit in units:
            sep_len = 2 if current_units else 0
            if current_units and current_len + sep_len + len(unit) > max_len:
                chunk_text = "\n\n".join(current_units).strip()
                if chunk_text:
                    chunks.append(chunk_text)

                # Build overlap prefix from the tail of the previous chunk
                if overlap > 0:
                    tail = chunk_text[-overlap:]
                    # Align tail to nearest word boundary so we don't start mid-word
                    first_space = tail.find(" ")
                    if first_space != -1 and len(chunk_text) > overlap:
                        tail = tail[first_space + 1 :].strip()
                    current_units = [tail, unit] if tail else [unit]
                    current_len = len("\n\n".join(current_units))
                else:
                    current_units = [unit]
                    current_len = len(unit)
            else:
                current_units.append(unit)
                current_len += sep_len + len(unit)

        if current_units:
            final_text = "\n\n".join(current_units).strip()
            if final_text:
                chunks.append(final_text)

        return chunks

    def chunk_sections(
        self,
        document_id: str,
        document_title: str,
        sections: list[ExtractedSection],
    ) -> list[DocumentChunk]:
        """Convert extracted sections into indexed DocumentChunk records."""
        result: list[DocumentChunk] = []
        chunk_idx = 0
        for section in sections:
            for piece in self._split_section_text(section.text):
                result.append(
                    DocumentChunk(
                        chunk_id=f"{document_id}_c{chunk_idx:04d}",
                        document_id=document_id,
                        document_title=document_title,
                        chunk_index=chunk_idx,
                        page_number=section.page_number,
                        section_title=section.section_title,
                        text=piece,
                        char_count=len(piece),
                    )
                )
                chunk_idx += 1
        return result
