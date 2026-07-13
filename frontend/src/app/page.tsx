"use client";

import { useCallback, useEffect, useState } from "react";
import { Film, Scissors } from "lucide-react";
import { UrlInput, type ProcessOptions } from "@/components/url-input";
import { ProgressPanel } from "@/components/progress-panel";
import { ClipsGrid } from "@/components/clips-grid";
import { ChunksViewer } from "@/components/chunks-viewer";
import { DownloadsPanel } from "@/components/downloads-panel";
import { API_URL, api, type JobResponse, type ClipsResponse } from "@/lib/api";

export default function Dashboard() {
  const [job, setJob] = useState<JobResponse | null>(null);
  const [clipsData, setClipsData] = useState<ClipsResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [apiAvailable, setApiAvailable] = useState(true);

  const pollStatus = useCallback(async (jobId: string) => {
    const status = await api.getStatus(jobId);
    setJob(status);

    if (
      status.status === "completed" ||
      status.status === "failed" ||
      status.clips_count > 0
    ) {
      try {
        const clips = await api.getClips(jobId);
        setClipsData(clips);
      } catch {
        /* clips not ready yet */
      }
    }

    return status;
  }, []);

  useEffect(() => {
    if (!job?.job_id) return;
    if (job.status === "completed" || job.status === "failed") return;

    const poll = async () => {
      const status = await pollStatus(job.job_id);
      if (status.status === "completed" || status.status === "failed") {
        setLoading(false);
      }
    };

    poll();
    const interval = setInterval(poll, 1500);
    return () => clearInterval(interval);
  }, [job?.job_id, job?.status, pollStatus]);

  useEffect(() => {
    let active = true;
    api
      .healthCheck()
      .then(() => active && setApiAvailable(true))
      .catch(() => active && setApiAvailable(false));
    return () => {
      active = false;
    };
  }, []);

  const handleSubmit = async (url: string, options: ProcessOptions) => {
    if (!apiAvailable) {
      setJob({
        job_id: "",
        status: "failed",
        progress: 0,
        message: "API server is unavailable. Start the backend and refresh.",
        youtube_url: url,
        transcript_available: false,
        clips_count: 0,
        rendered_count: 0,
        error: `API not reachable at ${API_URL}`,
      });
      return;
    }

    setLoading(true);
    setJob(null);
    setClipsData(null);
    try {
      const result = await api.process(url, {
        max_clips: options.maxClips,
        face_tracking: options.faceTracking,
        content_type: options.contentType,
      });
      setJob(result);
    } catch (e) {
      setJob({
        job_id: "",
        status: "failed",
        progress: 0,
        message: "Failed to start",
        youtube_url: url,
        transcript_available: false,
        clips_count: 0,
        rendered_count: 0,
        error: e instanceof Error ? e.message : "Unknown error",
      });
      setLoading(false);
    }
  };

  return (
    <main className="min-h-screen bg-background">
      <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-primary/10 via-background to-background pointer-events-none" />

      <header className="relative border-b border-border/50 backdrop-blur-sm">
        <div className="max-w-6xl mx-auto px-6 py-5 flex items-center gap-3">
          <div className="p-2 rounded-xl bg-primary/20">
            <Scissors className="h-6 w-6 text-primary" />
          </div>
          <div>
            <h1 className="text-xl font-bold gradient-text">Shorts Generator</h1>
            <p className="text-xs text-muted">AI-powered YouTube to viral shorts</p>
          </div>
        </div>
      </header>

      <div className="relative max-w-6xl mx-auto px-6 py-12 space-y-10">
        <section className="text-center space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-primary/30 bg-primary/10 text-xs text-primary">
            <Film className="h-3 w-3" />
            Chunked AI analysis · No hallucinations
          </div>
          <h2 className="text-4xl md:text-5xl font-bold tracking-tight">
            Turn long videos into{" "}
            <span className="gradient-text">viral shorts</span>
          </h2>
          <p className="text-muted max-w-xl mx-auto">
            Paste a YouTube URL. We chunk the transcript, analyze each segment
            with Gemini, merge the best moments, and render 9:16 shorts with
            captions and face tracking.
          </p>
          <UrlInput
            onSubmit={handleSubmit}
            loading={loading}
            disabled={!apiAvailable}
          />
          {!apiAvailable && (
            <div className="rounded-2xl border border-rose-500 bg-rose-500/10 px-4 py-3 text-sm text-rose-100">
              API server is unavailable at <span className="font-semibold">{API_URL}</span>.
              Start the backend with <code className="font-mono">.\run-api.cmd</code> and refresh.
            </div>
          )}
        </section>

        {job && (
          <section className="space-y-8 animate-in fade-in duration-500">
            <ProgressPanel job={job} />

            {clipsData && (
              <>
                <DownloadsPanel
                  jobId={clipsData.job_id}
                  clips={clipsData.clips}
                  rendered={clipsData.rendered}
                  downloadAllUrl={clipsData.download_all_url}
                  exportClipsUrl={clipsData.export_clips_url}
                />

                <div>
                  <h3 className="text-lg font-semibold mb-4">AI Selected Clips</h3>
                  <ClipsGrid
                    clips={clipsData.clips}
                    jobId={clipsData.job_id}
                    rendered={clipsData.rendered.filter((f) => f.type === "video")}
                  />
                </div>

                {clipsData.chunks.length > 0 && (
                  <ChunksViewer chunks={clipsData.chunks} />
                )}
              </>
            )}
          </section>
        )}

        {!job && (
          <section className="grid md:grid-cols-3 gap-4 text-center">
            {[
              { step: "1", title: "Download & Transcribe", desc: "yt-dlp + Whisper with timestamps" },
              { step: "2", title: "Chunk & Analyze", desc: "Overlapping chunks → Gemini → merge" },
              { step: "3", title: "Render Shorts", desc: "FFmpeg 9:16 + face crop + captions" },
            ].map((item) => (
              <div
                key={item.step}
                className="glass rounded-xl p-6 text-left"
              >
                <span className="text-2xl font-bold text-primary/50">{item.step}</span>
                <h4 className="font-semibold mt-2">{item.title}</h4>
                <p className="text-sm text-muted mt-1">{item.desc}</p>
              </div>
            ))}
          </section>
        )}
      </div>
    </main>
  );
}
