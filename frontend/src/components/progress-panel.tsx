"use client";

import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Badge } from "@/components/ui/badge";
import type { JobResponse } from "@/lib/api";

const STATUS_LABELS: Record<string, string> = {
  pending: "Starting",
  downloading: "Downloading",
  transcribing: "Transcribing",
  chunking: "Chunking transcript",
  analyzing: "AI analyzing chunks",
  merging: "Merging clips",
  rendering: "Rendering shorts",
  completed: "Complete",
  failed: "Failed",
};

export function ProgressPanel({ job }: { job: JobResponse }) {
  const variant =
    job.status === "completed"
      ? "success"
      : job.status === "failed"
        ? "error"
        : "default";

  return (
    <Card>
      <div className="flex items-center justify-between mb-4">
        <h3 className="font-semibold text-lg">
          {job.video_title || "Processing video"}
        </h3>
        <Badge variant={variant}>{STATUS_LABELS[job.status] || job.status}</Badge>
      </div>
      <Progress value={job.progress} className="mb-3" />
      <p className="text-sm text-muted">{job.message}</p>
      {job.status === "pending" && job.progress <= 5 && (
        <p className="text-sm text-amber-400/90 mt-2">
          Pipeline is starting… If this stays here, restart the API server.
        </p>
      )}
      {job.clips_count > 0 && job.rendered_count < job.clips_count && job.status === "completed" && (
        <p className="text-sm text-amber-400/90 mt-2">
          {job.rendered_count === 0
            ? "Clips were found but no MP4s were created — check API logs for render errors."
            : `Only ${job.rendered_count}/${job.clips_count} clips rendered. Missing clips often have no transcript in that time range.`}
        </p>
      )}
      {job.error && (
        <p className="text-sm text-red-400 mt-2">{job.error}</p>
      )}
      <div className="flex gap-4 mt-4 text-xs text-muted">
        <span>Clips: {job.clips_count}</span>
        <span>Rendered: {job.rendered_count}</span>
        <span className="font-mono">ID: {job.job_id.slice(0, 8)}...</span>
      </div>
    </Card>
  );
}
