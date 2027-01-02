import { useEffect, useRef, useState } from "react";
import {
  Aperture,
  Archive,
  Columns2,
  X,
  Film,
  Video,
  CarFront,
  Check,
  CircleAlert,
  Cpu,
  Eye,
  EyeOff,
  FolderOpen,
  Image as ImageIcon,
  LoaderCircle,
  Maximize,
  Minus,
  Plus,
  RotateCcw,
  ScanLine,
  ShieldCheck,
  SlidersHorizontal,
  Square,
  TrafficCone,
  UserRound,
} from "lucide-react";
import { RunLibrary } from "./RunLibrary";
import { SessionSettings } from "./SessionSettings";
import baseline from "../../../packages/contracts/manhattan.json";
import {
  desktop,
  friendly,
  type Photo,
  type Selection,
  type Preview,
  type Result,
  type Settings,
} from "./client";

const defaults: Settings = {
  model: "yolo26n",
  confidence: 0.25,
  people: false,
  device: "cpu",
  size: 640,
  mode: "detect",
  position: 0.5,
  save: false,
};
const example: Result = {
  width: 1280,
  height: 853,
  objects: baseline.objects,
  processing_ms: null,
};
const palette = [
  "#c3fa65",
  "#ffbd61",
  "#72d6ff",
  "#ff90bc",
  "#b9a1ff",
  "#56efca",
];
const title = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);
const iconFor = (s: string) =>
  ({ car: CarFront, person: UserRound, "traffic light": TrafficCone })[s] ??
  Aperture;

type SourceKind = "Photo" | "Video" | "Live";
const scenarios = {
  street: "Street scene",
  colors: "Color bars",
  timeout: "Timeout",
  partial: "Short frame",
  disconnect: "Disconnect",
};
type CameraType = "webcam" | "network" | "simulator";
const sources = { Photo: ImageIcon, Video: Film, Live: Video };

export default function App() {
  const [split, setSplit] = useState(false);
  const [secondBusy, setSecondBusy] = useState(false);
  return (
    <div className={split ? "shell split" : "shell"}>
      <Workspace split={split} onSplit={setSplit} secondBusy={secondBusy} />
      {split && <Workspace split secondary onWorking={setSecondBusy} />}
    </div>
  );
}

type WorkspaceProps = {
  split: boolean;
  secondary?: boolean;
  onSplit?: (enabled: boolean) => void;
  secondBusy?: boolean;
  onWorking?: (busy: boolean) => void;
};

function Workspace({
  split,
  secondary = false,
  onSplit,
  secondBusy = false,
  onWorking,
}: WorkspaceProps) {
  const slot = secondary ? 1 : 0;
  const feed = secondary ? "Feed B" : "Feed A";
  const panel = useRef<HTMLDialogElement>(null);
  const sample = useRef<{ time: number; frame: number } | null>(null);
  const [fps, setFps] = useState<number | null>(null);
  const [library, setLibrary] = useState(false);
  const [kind, setKind] = useState<SourceKind>(secondary ? "Live" : "Photo");
  const [clip, setClip] = useState<Selection | null>(null);
  const [address, setAddress] = useState(secondary ? "street" : "0");
  const [cameraType, setCameraType] = useState<CameraType>(
    secondary ? "simulator" : "webcam",
  );
  const simulator = cameraType === "simulator";
  const network = cameraType === "network";
  const [streamUrl, setStreamUrl] = useState("");
  const [stale, setStale] = useState(false);
  const streaming = kind !== "Photo";
  const camera = kind === "Live";
  const Icon = sources[kind];
  const [photo, setPhoto] = useState<Photo | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [settings, setSettings] = useState<Settings>(
    secondary ? { ...defaults, mode: "track", size: 320 } : defaults,
  );
  const [status, setStatus] = useState(
    secondary ? "Simulator ready" : "Opening sample",
  );
  const [error, setError] = useState("");
  const [working, setWorking] = useState(false);
  const [opening, setOpening] = useState(!secondary);
  const [labels, setLabels] = useState(true);
  const [filter, setFilter] = useState("");
  const [zoom, setZoom] = useState(1);
  const [dim, setDim] = useState([0, 0]);
  const [area, setArea] = useState([800, 540]);
  const holder = useRef<HTMLDivElement>(null);
  const live = useRef("");
  const cancelled = useRef(false);

  useEffect(() => {
    const observer = new ResizeObserver(([e]) =>
      setArea([e.contentRect.width, e.contentRect.height]),
    );
    observer.observe(holder.current!);
    if (!secondary) void open(true);
    return () => observer.disconnect();
  }, [secondary]);
  useEffect(
    () => () => {
      if (photo) URL.revokeObjectURL(photo.url);
    },
    [photo],
  );

  useEffect(
    () => () => {
      if (streamUrl) URL.revokeObjectURL(streamUrl);
    },
    [streamUrl],
  );

  useEffect(() => {
    setStale(false);
    if (!camera || !working || !streamUrl) return;
    const timer = setTimeout(() => setStale(true), 2000);
    return () => clearTimeout(timer);
  }, [camera, working, streamUrl]);

  function resetStream() {
    setFps(null);
    sample.current = null;
    setStreamUrl("");
    setDim([0, 0]);
    setResult(null);
    setError("");
    setZoom(1);
    setFilter("");
  }
  function switchTo(next: SourceKind) {
    if (next === kind || busy || secondBusy) return;
    onSplit?.(false);
    resetStream();
    setPhoto(null);
    setClip(null);
    setKind(next);
    if (camera) {
      setCameraType("webcam");
      setAddress("0");
    }
    setLabels(true);
    setSettings((prev) => ({
      ...prev,
      mode: next === "Photo" ? "detect" : "track",
      save: false,
    }));
    setStatus(next === "Live" ? "Ready to connect" : "Choose a video");
    if (next === "Photo") void open(true);
  }
  async function openVideo() {
    setOpening(true);
    try {
      const file = await desktop.openVideo();
      if (file) {
        resetStream();
        setClip(file);
        setSettings((prev) => ({ ...prev, save: false }));
        setStatus("Ready to analyze");
      }
    } catch (e) {
      setError(friendly(e));
    } finally {
      setOpening(false);
    }
  }
  async function open(sample = false) {
    setOpening(true);
    try {
      const next = await desktop.open(sample);
      if (!next) return;
      setPhoto(next);
      setError("");
      setZoom(1);
      setLabels(true);
      setFilter("");
      setDim([0, 0]);
      setResult(sample ? example : null);
      if (sample) setSettings(defaults);
      setStatus(sample ? "Example results" : "Ready to detect");
    } catch (e) {
      setError(friendly(e));
      setPhoto(null);
      setResult(null);
      setDim([0, 0]);
      setStatus("Open failed");
    } finally {
      setOpening(false);
    }
  }

  function change(update: Partial<Settings>) {
    setSettings((prev) => ({ ...prev, ...update }));
    setResult(null);
    setFilter("");
    setError("");
    if (streaming) resetStream();
    setStatus(
      camera
        ? simulator
          ? "Simulator ready"
          : "Ready to connect"
        : streaming
          ? clip
            ? "Ready to analyze"
            : "Choose a video"
          : "Ready to detect",
    );
  }
  function showFrame({ result: frame, url }: Preview) {
    if (frame.frame) {
      const now = performance.now();
      const previous = sample.current;
      if (!previous || now - previous.time >= 1000) {
        if (previous)
          setFps(
            (1000 * (frame.frame - previous.frame)) / (now - previous.time),
          );
        sample.current = { time: now, frame: frame.frame };
      }
    }
    setDim([frame.width, frame.height]);
    setStreamUrl(url);
    setResult(frame);
    if (!cancelled.current)
      setStatus(
        simulator ? "Simulated feed" : camera ? "Live" : "Analyzing video",
      );
  }

  async function analyze() {
    if (live.current || (!camera && !clip)) return;
    const session = crypto.randomUUID();
    live.current = session;
    cancelled.current = false;
    setWorking(true);
    onWorking?.(true);
    resetStream();
    setStatus(
      simulator
        ? "Starting simulator"
        : camera
          ? "Connecting camera"
          : "Loading video",
    );
    try {
      const input = simulator
        ? await desktop.simulator(address, slot)
        : camera
          ? await desktop.camera(address.trim(), slot)
          : clip!;
      if (cancelled.current) throw "stopped";
      let ended = false;
      let failed: unknown;
      // Only one IPC read in flight. Drain the final frame after completion,
      // including when a live source was stopped or disconnected.
      const job = desktop
        .detect(input.id, session, settings)
        .catch((e) => {
          failed = e;
        })
        .finally(() => {
          ended = true;
        });
      try {
        do {
          const last = ended;
          const frame = await desktop.latest(session);
          if (frame) showFrame(frame);
          if (last) break;
          if (!ended) await new Promise((resolve) => setTimeout(resolve, 33));
        } while (true);
      } catch (e) {
        await desktop.cancel(session);
        await job;
        throw e;
      }
      if (failed) throw failed;
      setStatus(camera ? "Stream ended" : "Video complete");
    } catch (e) {
      if (e === "stopped") setStatus("Stopped");
      else {
        setError(friendly(e));
        setStatus("Session failed");
      }
    } finally {
      live.current = "";
      setWorking(false);
      onWorking?.(false);
    }
  }

  async function detect() {
    if (!photo || live.current) return;
    const id = crypto.randomUUID();
    live.current = id;
    cancelled.current = false;
    setWorking(true);
    setStatus("Detecting objects");
    setError("");
    setFilter("");
    setResult(null);
    try {
      const output = await desktop.detect(photo.id, id, settings);
      if (cancelled.current) {
        setStatus("Cancelled");
        return;
      }
      if (output.width !== dim[0] || output.height !== dim[1])
        throw "source_changed";
      setResult(output);
      setLabels(true);
      setStatus("Detection complete");
    } catch (e) {
      if (e === "stopped" || (cancelled.current && e !== "interrupted")) {
        setStatus("Cancelled");
      } else {
        setError(friendly(e));
        setStatus("Detection failed");
      }
    } finally {
      live.current = "";
      setWorking(false);
    }
  }
  async function cancel() {
    if (!live.current) return;
    cancelled.current = true;
    setStatus(streaming ? "Stopping" : "Cancelling");
    try {
      await desktop.cancel(live.current);
    } catch (e) {
      setError(friendly(e));
    }
  }

  const counts = new Map<string, number>();
  for (const o of result?.objects ?? [])
    counts.set(o.label, (counts.get(o.label) ?? 0) + 1);
  const groups = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const color = (label: string) =>
    palette[groups.findIndex(([name]) => name === label) % palette.length];
  const [width, height] = dim;
  const scale = width ? Math.min(area[0] / width, area[1] / height) * zoom : 0;
  const busy = working || opening;
  const directions =
    settings.mode === "vertical"
      ? ["left", "right"]
      : settings.mode === "horizontal"
        ? ["up", "down"]
        : [];
  const src = streaming ? streamUrl : photo?.url;
  const mediaName = simulator
    ? "Simulated Nano camera"
    : camera
      ? network
        ? "Network stream"
        : "Camera " + address
      : streaming
        ? clip?.name
        : photo?.name;
  const device = result?.device ?? settings.device;
  const action = working ? (
    <button
      className="primary cancel"
      disabled={cancelled.current}
      onClick={cancel}
    >
      <Square size={16} /> {streaming ? "Stop" : "Cancel"}
    </button>
  ) : (
    <button
      className="primary"
      disabled={
        busy ||
        (camera ? !address.trim() : streaming ? !clip : !photo || !width)
      }
      onClick={streaming ? analyze : detect}
    >
      <ScanLine size={19} />{" "}
      {simulator
        ? "Start simulator"
        : camera
          ? "Start camera"
          : "Run detection"}
    </button>
  );
  const details = (
    <aside>
      <section className="controls">
        <h2>
          <SlidersHorizontal size={17} /> Detection settings
        </h2>
        <SessionSettings
          settings={settings}
          change={change}
          busy={busy}
          streaming={streaming}
        />
        {!split && action}
      </section>
      <section className="results">
        <div className="flex items-center justify-between">
          <h2>Detections</h2>
          <b className="total">{result?.objects.length ?? "—"}</b>
        </div>
        {groups.length > 0 && (
          <p>
            {filter
              ? "Showing " + filter + " only"
              : groups.length +
                " " +
                (groups.length === 1 ? "class" : "classes") +
                " detected"}
          </p>
        )}
        <div className="classes">
          {groups.map(([label, n]) => {
            const Icon = iconFor(label);
            return (
              <button
                key={label}
                aria-pressed={filter === label}
                title="Filter boxes by class"
                onClick={() => {
                  setFilter(filter === label ? "" : label);
                  setLabels(true);
                }}
              >
                <i style={{ background: color(label) }} />
                <Icon size={16} />
                {title(label)}
                <span className="grow" />
                {filter === label && <Check size={14} />}
                <b>{n}</b>
              </button>
            );
          })}
          {!groups.length && (
            <p>
              {working && !result
                ? "Loading detector…"
                : result
                  ? "No objects above threshold."
                  : simulator
                    ? "Start the simulator to see results."
                    : camera
                      ? "Start a camera to see results."
                      : "Run detection to see results."}
            </p>
          )}
        </div>
      </section>
    </aside>
  );
  return (
    <>
      {!secondary && (
        <header className="flex items-center">
          <img width="32" height="32" src="/mark.svg" alt="" />
          <strong>FrameScout</strong>
          <span className="divider" />
          <nav aria-label="Input source">
            {(Object.keys(sources) as SourceKind[]).map((key) => {
              const Symbol = sources[key];
              return (
                <button
                  key={key}
                  disabled={(busy || secondBusy) && kind !== key}
                  aria-pressed={kind === key}
                  onClick={() => switchTo(key)}
                >
                  <Symbol size={16} />
                  {key}
                </button>
              );
            })}
          </nav>
          <div className="grow" />
          <span className="privacy flex items-center gap-2">
            <ShieldCheck size={16} /> Local processing
          </span>
          {camera && (
            <button
              className="open splitToggle"
              aria-pressed={split}
              disabled={secondBusy}
              onClick={() => onSplit?.(!split)}
            >
              <Columns2 size={16} />
              {split ? "Single feed" : "Dual view"}
            </button>
          )}
          <button
            className="open"
            disabled={busy || secondBusy}
            onClick={() => setLibrary(true)}
          >
            <Archive size={16} />
            Saved runs
          </button>
          {!camera && (
            <button
              className="open"
              onClick={() => (streaming ? openVideo() : open())}
              disabled={busy}
            >
              <FolderOpen size={17} />
              {streaming ? "Open video" : "Open photo"}
            </button>
          )}
        </header>
      )}
      {library && <RunLibrary onClose={() => setLibrary(false)} />}
      <div
        className="workspace"
        role="region"
        aria-label={split ? feed : "Inspector"}
      >
        <main>
          <section className="viewer" aria-label={kind + " preview"}>
            <div className="bar flex items-center gap-3">
              {split ? (
                <strong className="feedTitle">{feed}</strong>
              ) : (
                <Icon size={17} />
              )}
              {camera ? (
                <div className="camera">
                  <select
                    disabled={busy}
                    aria-label="Camera type"
                    value={cameraType}
                    onChange={(e) => {
                      const next = e.target.value as CameraType;
                      setCameraType(next);
                      setAddress(
                        next === "simulator"
                          ? "street"
                          : next === "network"
                            ? ""
                            : "0",
                      );
                      change({ save: false });
                      setStatus(
                        next === "simulator"
                          ? "Simulator ready"
                          : "Ready to connect",
                      );
                    }}
                  >
                    <option value="webcam">Webcam</option>
                    <option value="network">Network</option>
                    <option value="simulator">Nano simulator</option>
                  </select>
                  {simulator ? (
                    <select
                      aria-label="Simulation scenario"
                      disabled={busy}
                      value={address}
                      onChange={(e) => {
                        setAddress(e.target.value);
                        change({ save: false });
                      }}
                    >
                      {Object.entries(scenarios).map(([value, title]) => (
                        <option key={value} value={value}>
                          {title}
                        </option>
                      ))}
                    </select>
                  ) : (
                    <input
                      disabled={busy}
                      aria-label={network ? "Stream URL" : "Camera index"}
                      type={network ? "url" : "number"}
                      min={0}
                      max={99}
                      placeholder={network ? "rtsp://camera.local/stream" : "0"}
                      autoComplete="off"
                      spellCheck={false}
                      value={address}
                      onChange={(e) => {
                        setAddress(e.target.value);
                        change({ save: false });
                      }}
                    />
                  )}
                </div>
              ) : (
                <b className="truncate">
                  {mediaName ?? (streaming ? "No video" : "No photo")}
                </b>
              )}
              {photo?.sample && <span className="tag">SAMPLE</span>}
              {!camera && <div className="grow" />}
              <button
                className="labelButton"
                aria-label="Labels"
                disabled={!result}
                aria-pressed={labels}
                onClick={() => setLabels(!labels)}
              >
                {labels ? <Eye size={16} /> : <EyeOff size={16} />}
                <span>Labels</span>
              </button>
            </div>
            <div className="stage" ref={holder}>
              <div
                className="canvas"
                style={{ width: width * scale, height: height * scale }}
              >
                {src && (
                  <img
                    className="photo"
                    alt={mediaName}
                    src={src}
                    onLoad={
                      streaming
                        ? undefined
                        : (e) =>
                            setDim([
                              e.currentTarget.naturalWidth,
                              e.currentTarget.naturalHeight,
                            ])
                    }
                    onError={
                      streaming
                        ? () => setError(friendly("preview_failed"))
                        : () => {
                            setDim([0, 0]);
                            setResult(null);
                            setStatus("Open failed");
                            setError(friendly("unreadable_photo"));
                          }
                    }
                  />
                )}
                {streaming && src && directions.length > 0 && (
                  <div
                    className={"count-line " + settings.mode}
                    style={
                      settings.mode === "vertical"
                        ? { left: settings.position * 100 + "%" }
                        : { top: settings.position * 100 + "%" }
                    }
                  />
                )}
                {labels &&
                  width > 0 &&
                  result?.objects.map(
                    (
                      { label, xyxy: [x, y, r, b], confidence, track_id },
                      i,
                    ) => {
                      if (filter && label !== filter) return null;
                      const compact = (r - x) * scale < 45;
                      return (
                        <div
                          key={i}
                          title={
                            label + " " + Math.round(confidence * 100) + "%"
                          }
                          className="box"
                          style={{
                            borderColor: color(label),
                            top: y * scale,
                            left: x * scale,
                            width: (r - x) * scale,
                            height: (b - y) * scale,
                          }}
                        >
                          <span
                            className={
                              compact && !filter && track_id == null
                                ? "small-label"
                                : ""
                            }
                            style={{
                              background: color(label),
                              top: y * scale < 22 ? 0 : -20,
                              right:
                                x * scale > width * scale - 100 ? 0 : undefined,
                            }}
                          >
                            {track_id != null && "#" + track_id + " "}
                            {label} {Math.round(confidence * 100)}%
                          </span>
                        </div>
                      );
                    },
                  )}
              </div>
              {!src && !working && (
                <div className="placeholder">
                  <Icon size={35} />
                  <b>
                    {opening
                      ? "Loading…"
                      : simulator
                        ? "Nano camera simulator"
                        : camera
                          ? network
                            ? "Connect a camera stream"
                            : "Connect a webcam"
                          : streaming
                            ? clip
                              ? "Video ready"
                              : "Choose a video"
                            : "Open a photo to begin"}
                  </b>
                  {streaming && (
                    <span>
                      {simulator
                        ? address === "street"
                          ? "Pan across a sample photo at up to 5 FPS."
                          : address === "colors"
                            ? "Check the red, green, blue and white bars."
                            : "The simulator will send 10 frames before the selected fault."
                        : camera
                          ? network
                            ? "Enter an RTSP, HTTP or HTTPS URL above."
                            : "Camera 0 is usually the default webcam."
                          : clip
                            ? "Select Run detection to analyze every frame."
                            : "MP4, AVI, MOV, MKV, M4V or WebM"}
                    </span>
                  )}
                  {simulator && (
                    <span>160 × 120 · RGB565 · No hardware needed</span>
                  )}
                  {streaming && !camera && !clip && (
                    <button
                      className="open"
                      disabled={busy}
                      onClick={openVideo}
                    >
                      <FolderOpen size={16} />
                      Browse files
                    </button>
                  )}
                </div>
              )}
              {stale && working && !cancelled.current && (
                <div role="status" className="progress">
                  <CircleAlert size={17} />
                  Waiting for a new frame
                </div>
              )}
              {working && (!streaming || !src || cancelled.current) && (
                <div className="progress">
                  <LoaderCircle className="spin" size={18} /> {status}…
                </div>
              )}
            </div>
            {streaming && (
              <div className="stats">
                <span>
                  Frame <b>{result?.frame ?? "—"}</b>
                </span>
                <span title="Estimated processing rate from frame numbers at preview arrival">
                  FPS <b>{fps?.toFixed(1) ?? "—"}</b>
                </span>
                <span>
                  Objects <b>{result?.objects.length ?? "—"}</b>
                </span>
                {camera && (
                  <>
                    <span title="From frame arrival on this computer to preview encoding">
                      Age{" "}
                      <b>
                        {result?.age_ms != null
                          ? Math.round(result.age_ms) + " ms"
                          : "—"}
                      </b>
                    </span>
                    <span title="Frames skipped before inference">
                      Dropped <b>{result?.dropped ?? "—"}</b>
                    </span>
                  </>
                )}
                {directions.map((d) => (
                  <span key={d}>
                    {title(d)}{" "}
                    <b>{result ? (result.crossings?.[d] ?? 0) : "—"}</b>
                  </span>
                ))}
              </div>
            )}
            <div className="bar bottom flex items-center gap-2">
              <span className="mono">
                {width ? width + " × " + height + " px" : "—"}
              </span>
              <div className="grow" />
              <button
                aria-label="Zoom out"
                disabled={zoom <= 0.5}
                onClick={() => setZoom(zoom - 0.25)}
              >
                <Minus size={16} />
              </button>
              <span className="mono zoom">{Math.round(zoom * 100)}%</span>
              <button
                aria-label="Zoom in"
                disabled={zoom >= 3}
                onClick={() => setZoom(zoom + 0.25)}
              >
                <Plus size={16} />
              </button>
              <button
                aria-label="Fit to window"
                title="Fit to window"
                onClick={() => setZoom(1)}
              >
                <Maximize size={15} />
              </button>
            </div>
          </section>

          {split ? (
            <div className="feedActions">
              <button
                className="open"
                onClick={() => panel.current?.showModal()}
              >
                <SlidersHorizontal size={16} />
                Settings & counts
              </button>
              {action}
              <dialog
                className="feedPanel"
                ref={panel}
                aria-label={feed + " settings and counts"}
              >
                <div className="feedPanelTitle">
                  <strong>{feed}</strong>
                  <button
                    className="open"
                    onClick={() => panel.current?.close()}
                  >
                    <X size={15} />
                    Done
                  </button>
                </div>
                {details}
              </dialog>
            </div>
          ) : (
            details
          )}
        </main>
        {error && (
          <div className="error" role="alert">
            <CircleAlert size={17} />
            {error}
          </div>
        )}
        <footer className="flex items-center gap-2">
          <span className={error ? "dot bad" : "dot"} />
          <span role="status">{status}</span>
          {result?.processing_ms != null && (
            <span className="mono">
              · {Math.round(result.processing_ms)} ms
            </span>
          )}
          <div className="grow" />
          {result?.run_id && !working && (
            <button
              onClick={() =>
                desktop
                  .openRun(result.run_id!)
                  .catch((e) => setError(friendly(e)))
              }
            >
              <FolderOpen size={14} />
              Open run
            </button>
          )}
          {!streaming && !photo?.sample && (
            <button onClick={() => open(true)} disabled={busy}>
              <RotateCcw size={13} /> Load sample
            </button>
          )}
          <Cpu size={14} /> {device.toUpperCase()} <span className="divider" />{" "}
          {settings.size} px
          <span className="divider" />{" "}
          {settings.save ? "Saving on" : "Saving off"}
        </footer>
      </div>
    </>
  );
}
