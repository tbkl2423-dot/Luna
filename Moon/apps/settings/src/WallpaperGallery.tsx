import { useEffect, useRef, useState } from "react";
import { Card } from "./controls";
import { applyWallpaperFile, clearWallpaper, loadWallpaperPreview, pickImage, wallpaperEngineRunning } from "./config";

interface WallpaperTexts {
  wallpaperGalleryTitle: string;
  wallpaperGalleryHint: string;
  wallpaperApplying: string;
  wallpaperApplied: string;
  wallpaperApplyError: string;
  wallpaperFromPc: string;
  wallpaperFromPcLabel: string;
  wallpaperOff: string;
  wallpaperEngineHint: string;
  logoImages: string;
}

/** Marks the computer's own image tile while it is being applied. */
const FROM_PC = 0;
/** Marks the "off" tile while Windows' own desktop is being put back. */
const OFF = -1;

/** Mounted only in Appearance. No polling, full-size image decoding or remote URLs. */
export function WallpaperGallery({ texts, onApplied }: { texts: WallpaperTexts; onApplied: (preview: string | null) => void }) {
  const [pending, setPending] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const [applied, setApplied] = useState(false);
  const [engine, setEngine] = useState(false);
  const busy = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    let alive = true;
    mounted.current = true;
    void (async () => {
      const running = await wallpaperEngineRunning().catch(() => false);
      if (!alive) return;
      setEngine(running);
    })();
    return () => { alive = false; mounted.current = false; };
  }, []);

  /** An image from the computer: Windows' dialog, then the same flow. */
  const chooseFromPc = async () => {
    if (busy.current) return;
    const path = await pickImage(texts.logoImages).catch(() => null);
    if (!path) return;
    busy.current = true;
    setPending(FROM_PC);
    setFailed(false);
    setApplied(false);
    try {
      await applyWallpaperFile(path);
      const preview = await loadWallpaperPreview();
      if (preview) onApplied(preview);
      if (mounted.current) setApplied(true);
    } catch {
      if (mounted.current) setFailed(true);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(null);
    }
  };

  /** Windows' own desktop again: no wallpaper picture at all. */
  const chooseOff = async () => {
    if (busy.current) return;
    busy.current = true;
    setPending(OFF);
    setFailed(false);
    setApplied(false);
    try {
      await clearWallpaper();
      onApplied(null);
      if (mounted.current) setApplied(true);
    } catch {
      if (mounted.current) setFailed(true);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(null);
    }
  };

  return <Card title={texts.wallpaperGalleryTitle}>
    <p className="wallpaper-hint">{texts.wallpaperGalleryHint}</p>
    <div className="wallpaper-grid">
      <button type="button" className="wallpaper-choice wallpaper-choice-wide" title={texts.wallpaperFromPcLabel}
        aria-label={texts.wallpaperFromPcLabel} aria-busy={pending === FROM_PC || undefined}
        disabled={pending !== null} onClick={() => void chooseFromPc()}>
        <span className="wallpaper-image wallpaper-pick">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <rect x="3.5" y="4.5" width="17" height="15" rx="3" /><circle cx="9" cy="10" r="1.6" /><path d="m4 17 5-4.5 4 3.5 2.5-2 4.5 3.5" />
          </svg>
          <span className="wallpaper-pick-label">{texts.wallpaperFromPc}</span>
        </span>
      </button>
      <button type="button" className="wallpaper-choice wallpaper-choice-wide" title={texts.wallpaperOff}
        aria-label={texts.wallpaperOff} aria-busy={pending === OFF || undefined}
        disabled={pending !== null} onClick={() => void chooseOff()}>
        <span className="wallpaper-image wallpaper-pick">
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true">
            <circle cx="12" cy="12" r="8.5" /><path d="m6 18 12-12" />
          </svg>
          <span className="wallpaper-pick-label">{texts.wallpaperOff}</span>
        </span>
      </button>
    </div>
    <p className="wallpaper-status" role={failed ? "alert" : "status"}>
      {pending !== null ? texts.wallpaperApplying : failed ? texts.wallpaperApplyError : applied ? texts.wallpaperApplied : engine ? texts.wallpaperEngineHint : ""}
    </p>
  </Card>;
}
