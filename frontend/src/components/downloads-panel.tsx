"use client";

import { Download, FileArchive, FileJson, Subtitles } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { api, type ClipCandidate, type RenderedFile } from "@/lib/api";

function baseName(filename: string): string {
  return filename.replace(/\.(mp4|srt)$/i, "");
}

export function DownloadsPanel({
  jobId,
  clips,
  rendered,
  downloadAllUrl,
  exportClipsUrl,
}: {
  jobId: string;
  clips: ClipCandidate[];
  rendered: RenderedFile[];
  downloadAllUrl: string | null;
  exportClipsUrl: string | null;
}) {
  const videos = rendered.filter((f) => f.type === "video");
  const subtitles = rendered.filter((f) => f.type === "subtitle");
  const srtByBase = new Map(subtitles.map((s) => [baseName(s.filename), s]));

  if (!clips.length && !videos.length) {
    return null;
  }

  const zipHref = downloadAllUrl ? api.downloadAllZipUrl(jobId) : null;
  const jsonHref = exportClipsUrl ? api.exportClipsUrl(jobId) : null;

  return (
    <Card className="border-primary/30">
      <h3 className="font-semibold text-lg mb-1">Download shorts</h3>
      <p className="text-sm text-muted mb-4">
        Save rendered MP4s, captions, or export clip metadata.
      </p>

      <div className="flex flex-wrap gap-2 mb-6">
        {zipHref && videos.length > 0 && (
          <a href={zipHref} download={`shorts_${jobId.slice(0, 8)}.zip`}>
            <Button size="lg">
              <FileArchive className="h-4 w-4 mr-2" />
              Download all as ZIP ({videos.length} videos)
            </Button>
          </a>
        )}
        {jsonHref && clips.length > 0 && (
          <a href={jsonHref} download={`clips_${jobId.slice(0, 8)}.json`}>
            <Button variant="outline" size="lg">
              <FileJson className="h-4 w-4 mr-2" />
              Export clip list (JSON)
            </Button>
          </a>
        )}
      </div>

      {videos.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-medium text-muted">Individual shorts</h4>
          <ul className="divide-y divide-border rounded-lg border border-border overflow-hidden">
            {videos.map((file) => {
              const srt = srtByBase.get(baseName(file.filename));
              return (
                <li
                  key={file.filename}
                  className="flex items-center justify-between gap-3 px-4 py-3 bg-surface/50"
                >
                  <span className="text-sm truncate font-mono">{file.filename}</span>
                  <div className="flex gap-2 shrink-0">
                    <a
                      href={api.downloadUrl(jobId, file.filename)}
                      download={file.filename}
                    >
                      <Button variant="default" size="sm">
                        <Download className="h-3 w-3 mr-1" />
                        MP4
                      </Button>
                    </a>
                    {srt && (
                      <a
                        href={api.downloadSubtitleUrl(jobId, srt.filename)}
                        download={srt.filename}
                      >
                        <Button variant="outline" size="sm">
                          <Subtitles className="h-3 w-3 mr-1" />
                          SRT
                        </Button>
                      </a>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {!videos.length && clips.length > 0 && (
        <p className="text-sm text-muted">
          Clips are ready but not rendered yet. Run with auto-render enabled, then
          refresh this page.
        </p>
      )}
    </Card>
  );
}
