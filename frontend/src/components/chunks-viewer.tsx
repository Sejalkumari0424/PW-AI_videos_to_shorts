"use client";

import { Layers } from "lucide-react";
import { Card } from "@/components/ui/card";
import type { TranscriptChunk } from "@/lib/api";

function formatTime(sec: number) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function ChunksViewer({ chunks }: { chunks: TranscriptChunk[] }) {
  if (!chunks.length) return null;

  return (
    <Card>
      <div className="flex items-center gap-2 mb-4">
        <Layers className="h-5 w-5 text-primary" />
        <h3 className="font-semibold">Transcript Chunks</h3>
        <span className="text-xs text-muted ml-auto">
          {chunks.length} chunks (overlap-enabled)
        </span>
      </div>
      <div className="space-y-3 max-h-80 overflow-y-auto">
        {chunks.map((chunk) => (
          <div
            key={chunk.chunk_id}
            className="rounded-lg border border-border bg-surface p-3 text-sm"
          >
            <div className="flex items-center justify-between mb-2 text-xs text-muted font-mono">
              <span>Chunk #{chunk.chunk_id}</span>
              <span>
                {formatTime(chunk.start_time)} – {formatTime(chunk.end_time)}
              </span>
              <span>{chunk.token_count} tokens</span>
            </div>
            <p className="text-muted-foreground text-xs leading-relaxed">
              {chunk.text_preview}
            </p>
          </div>
        ))}
      </div>
    </Card>
  );
}
