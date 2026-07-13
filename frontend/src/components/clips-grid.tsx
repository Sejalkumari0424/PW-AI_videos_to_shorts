"use client";

import { Download, ExternalLink, Play, Zap } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import type { ClipCandidate } from "@/lib/api";
import { api } from "@/lib/api";

function formatTime(sec: number) {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${s.toString().padStart(2, "0")}`;
}

export function ClipsGrid({
  clips,
  jobId,
  rendered,
}: {
  clips: ClipCandidate[];
  jobId: string;
  rendered: { filename: string; download_url: string; type?: string }[];
}) {
  if (!clips.length) {
    return (
      <Card className="text-center text-muted py-12">
        No clips detected yet. AI is analyzing transcript chunks...
      </Card>
    );
  }

  return (
    <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
      {clips.map((clip, i) => {
        const renderedFile = rendered[i];
        const score = clip.normalized_score ?? clip.score;
        const downloadUrl = renderedFile
          ? api.downloadUrl(jobId, renderedFile.filename)
          : null;

        return (
          <Card key={i} className="hover:border-primary/50 transition-colors">
            <div className="flex items-start justify-between mb-3">
              <Badge variant="default">
                <Zap className="h-3 w-3 mr-1 inline" />
                {Math.round(score)}
              </Badge>
              {clip.hook_type && (
                <span className="text-xs text-muted capitalize">
                  {clip.hook_type}
                </span>
              )}
            </div>
            <h4 className="font-semibold mb-2 line-clamp-2">{clip.title}</h4>
            {clip.description && (
              <p className="text-sm text-muted-foreground mb-2 line-clamp-3">
                {clip.description}
              </p>
            )}
            <p className="text-xs text-muted mb-3 line-clamp-2">{clip.reason}</p>
            {clip.source_timestamp_url && (
              <a
                href={clip.source_timestamp_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 text-xs text-primary hover:underline mb-3"
              >
                <ExternalLink className="h-3 w-3" />
                Watch in full video at {formatTime(clip.start)}
              </a>
            )}
            <div className="text-xs text-muted mb-4 font-mono">
              {formatTime(clip.start)} → {formatTime(clip.end)}
              <span className="ml-2">
                ({Math.round(clip.end - clip.start)}s)
              </span>
            </div>
            <div className="flex gap-2">
              {downloadUrl ? (
                <>
                  <a href={downloadUrl} target="_blank" rel="noopener noreferrer">
                    <Button variant="outline" size="sm">
                      <Play className="h-3 w-3 mr-1" />
                      Preview
                    </Button>
                  </a>
                  <a href={downloadUrl} download={renderedFile.filename}>
                    <Button variant="default" size="sm">
                      <Download className="h-3 w-3 mr-1" />
                      MP4
                    </Button>
                  </a>
                </>
              ) : (
                <span className="text-xs text-muted">Rendering...</span>
              )}
            </div>
          </Card>
        );
      })}
    </div>
  );
}
