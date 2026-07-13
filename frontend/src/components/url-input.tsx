"use client";

import { useState, useEffect } from "react";
import { Sparkles, Youtube, Zap } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { api } from "@/lib/api";

export interface ProcessOptions {
  maxClips: number;
  faceTracking: boolean;
  contentType: string | null;
}

interface UrlInputProps {
  onSubmit: (url: string, options: ProcessOptions) => void;
  loading?: boolean;
  disabled?: boolean;
}

interface CategoryOption {
  key: string;
  label: string;
}

export function UrlInput({ onSubmit, loading, disabled }: UrlInputProps) {
  const [url, setUrl] = useState("");
  const [maxClips, setMaxClips] = useState(5);
  const [faceTracking, setFaceTracking] = useState(true);
  const [contentType, setContentType] = useState<string>("auto");
  const [categories, setCategories] = useState<CategoryOption[]>([]);

  useEffect(() => {
    api.getCategories().then((res) => {
      setCategories(res.categories);
    }).catch(() => {
      // Use defaults if API fails
      setCategories([
        { key: "motivation", label: "Motivation" },
        { key: "storytelling", label: "Storytelling" },
        { key: "topic_explanation", label: "Topic Explanation" },
        { key: "tips_and_tricks", label: "Tips & Tricks" },
        { key: "qa", label: "Q&A" },
        { key: "interview", label: "Interview" },
        { key: "podcast", label: "Podcast" },
        { key: "case_study", label: "Case Study" },
        { key: "news", label: "News / Current Affairs" },
        { key: "tutorial", label: "Tutorial / How-To-Use" },
      ]);
    });
  }, []);

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (url.trim()) {
      onSubmit(url.trim(), {
        maxClips,
        faceTracking,
        contentType: contentType === "auto" ? null : contentType,
      });
    }
  };

  const selectedLabel = contentType === "auto"
    ? "Auto-detect"
    : categories.find((c) => c.key === contentType)?.label ?? contentType;

  return (
    <form onSubmit={handleSubmit} className="w-full max-w-2xl mx-auto space-y-4">
      <div className="flex gap-2">
        <div className="relative flex-1">
          <Youtube className="absolute left-3 top-1/2 -translate-y-1/2 h-5 w-5 text-muted" />
          <Input
            type="url"
            placeholder="Paste YouTube URL..."
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className="pl-11"
            disabled={loading || disabled}
          />
        </div>
        <Button type="submit" size="lg" disabled={loading || disabled || !url.trim()}>
          {loading ? (
            <span className="animate-pulse">Processing...</span>
          ) : (
            <>
              <Sparkles className="mr-2 h-4 w-4" />
              Generate Shorts
            </>
          )}
        </Button>
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-left text-sm">
        <label className="flex flex-col gap-1 glass rounded-lg px-3 py-2">
          <span className="text-muted text-xs">Max clips</span>
          <input
            type="number"
            min={1}
            max={10}
            value={maxClips}
            onChange={(e) => setMaxClips(Number(e.target.value) || 5)}
            disabled={loading || disabled}
            className="bg-transparent border border-border rounded px-2 py-1 w-full"
          />
        </label>

        <label className="flex flex-col gap-1 glass rounded-lg px-3 py-2">
          <span className="text-muted text-xs" id="content-type-label">Content Type</span>
          <select
            id="content-type"
            aria-labelledby="content-type-label"
            value={contentType}
            onChange={(e) => setContentType(e.target.value)}
            disabled={loading || disabled}
            className="bg-black border border-border rounded px-2 py-1 w-full text-sm text-white"
          >
            <option value="auto">✨ Auto-detect</option>
            {categories.map((cat) => (
              <option key={cat.key} value={cat.key}>
                {cat.label}
              </option>
            ))}
          </select>
        </label>

        <label className="flex items-center gap-2 glass rounded-lg px-3 py-2 cursor-pointer">
          <input
            type="checkbox"
            checked={faceTracking}
            onChange={(e) => setFaceTracking(e.target.checked)}
            disabled={loading || disabled}
          />
          <span>Face tracking crop</span>
        </label>
      </div>

      {contentType !== "auto" && (
        <div className="flex items-center gap-2 text-xs text-muted glass rounded-lg px-3 py-2">
          <Zap className="h-3 w-3 text-yellow-400" />
          <span>
            <span className="text-white font-medium">Analysis Mode:</span>{" "}
            {selectedLabel}
            {" "}— using optimized prompt for this content type
          </span>
        </div>
      )}

      <p className="text-xs text-muted text-center">
        Auto-detect picks the best analysis strategy automatically. Select a content type manually for better results.
        Captions are displayed in Hinglish (Roman-script Hindi).
      </p>
    </form>
  );
}
