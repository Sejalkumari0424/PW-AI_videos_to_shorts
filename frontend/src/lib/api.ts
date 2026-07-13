function getDefaultApiUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) {
    return process.env.NEXT_PUBLIC_API_URL;
  }

  if (typeof window !== "undefined") {
    return `${window.location.protocol}//${window.location.hostname}:8080`;
  }

  return "http://127.0.0.1:8080";
}

export const API_URL = getDefaultApiUrl();

if (typeof window !== "undefined") {
  console.debug("[api] API_URL", API_URL);
}

export type JobStatus =
  | "pending"
  | "downloading"
  | "transcribing"
  | "chunking"
  | "analyzing"
  | "merging"
  | "rendering"
  | "completed"
  | "failed";

export interface JobResponse {
  job_id: string;
  status: JobStatus;
  progress: number;
  message: string;
  youtube_url: string;
  video_title?: string;
  transcript_available: boolean;
  clips_count: number;
  rendered_count: number;
  error?: string;
}

export interface ClipCandidate {
  title: string;
  start: number;
  end: number;
  score: number;
  reason: string;
  hook_type?: string;
  normalized_score?: number;
  hashtags?: string[];
  description?: string;
  source_url?: string;
  source_timestamp_url?: string;
}

export interface TranscriptChunk {
  chunk_id: number;
  start_time: number;
  end_time: number;
  token_count: number;
  text_preview: string;
}

export interface RenderedFile {
  filename: string;
  type: "video" | "subtitle";
  download_url: string;
}

export interface ClipsResponse {
  job_id: string;
  status: JobStatus;
  youtube_url?: string;
  video_title?: string;
  clips: ClipCandidate[];
  rendered: RenderedFile[];
  chunks: TranscriptChunk[];
  transcript_available: boolean;
  download_all_url: string | null;
  export_clips_url: string | null;
}

export interface HealthResponse {
  status: string;
  service: string;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...options,
      headers: {
        "Content-Type": "application/json",
        ...options?.headers,
      },
    });
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(
      `Cannot reach API at ${API_URL}.\n` +
        `1) In project root run: .\\run-api.ps1 or .\\run-api.cmd\n` +
        `2) Check http://127.0.0.1:8080/health in browser\n` +
        `3) Restart frontend after changing .env: cd frontend && npm run dev\n\n` +
        `${message}`
    );
  }
  if (!res.ok) {
    const err = await res.text();
    if (err.includes("redis") || err.includes("6379")) {
      throw new Error(
        "Redis connection failed. In .env set REDIS_URL=redis://localhost:6379/0 (not redis://redis:6379). " +
          "Ensure Redis is running: redis-cli ping"
      );
    }
    throw new Error(err || `Request failed: ${res.status}`);
  }
  return res.json();
}

export const api = {
  healthCheck: () => request<HealthResponse>("/health"),
  process: (
    youtube_url: string,
    options?: {
      max_clips?: number;
      face_tracking?: boolean;
      add_captions?: boolean;
      content_type?: string | null;
    }
  ) =>
    request<JobResponse>("/api/process", {
      method: "POST",
      body: JSON.stringify({
        youtube_url,
        max_clips: options?.max_clips ?? 5,
        auto_render: true,
        add_captions: options?.add_captions !== false,
        face_tracking: options?.face_tracking ?? true,
        content_type: options?.content_type ?? null,
      }),
    }),

  getCategories: () =>
    request<{ categories: Array<{ key: string; label: string }>; default: string }>("/api/categories"),

  getStatus: (jobId: string) => request<JobResponse>(`/api/status/${jobId}`),

  getClips: (jobId: string) => request<ClipsResponse>(`/api/clips/${jobId}`),

  downloadUrl: (jobId: string, filename: string) =>
    `${API_URL}/api/clips/${jobId}/download/${filename}`,

  downloadSubtitleUrl: (jobId: string, filename: string) =>
    `${API_URL}/api/clips/${jobId}/download-subtitle/${filename}`,

  downloadAllZipUrl: (jobId: string) =>
    `${API_URL}/api/clips/${jobId}/download-all`,

  exportClipsUrl: (jobId: string) =>
    `${API_URL}/api/clips/${jobId}/export`,
};
