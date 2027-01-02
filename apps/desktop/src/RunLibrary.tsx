import { useEffect, useRef, useState } from "react";
import {
  Archive,
  ArrowUpRight,
  Camera,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  FileText,
  Film,
  FolderOpen,
  Image,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import {
  desktop,
  friendly,
  type Inspection,
  type RunPage,
  type RunQuery,
} from "./client";
import "./library.css";

const sources: Record<string, string> = {
  photo: "Photo",
  video: "Video",
  network: "Network",
  webcam: "Webcam",
  nano: "Nano",
  nano_sim: "Nano simulator",
  unknown: "Unknown",
};
const blank: RunQuery = {
  search: "",
  source: "",
  start: "",
  end: "",
  offset: 0,
};
const grouped = (n: number | null) => (n == null ? "—" : n.toLocaleString());
const date = (id: string) =>
  id.slice(0, 4) + "-" + id.slice(4, 6) + "-" + id.slice(6, 8);
const time = (id: string) =>
  id.slice(9, 11) + ":" + id.slice(11, 13) + ":" + id.slice(13, 15);
const size = (n: number) =>
  n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KB"
      : (n / 1048576).toFixed(1) + " MB";
const status = (s: string) =>
  s === "running" ? "Unfinalized" : s[0].toUpperCase() + s.slice(1);

function Pager({
  offset,
  count,
  limit,
  change,
}: {
  offset: number;
  count: number;
  limit: number;
  change: (n: number) => void;
}) {
  if (count <= limit) return null;
  return (
    <div className="pager">
      <button
        aria-label="Previous page"
        disabled={offset === 0}
        onClick={() => change(Math.max(0, offset - limit))}
      >
        <ChevronLeft size={16} />
      </button>
      {offset + 1}–{Math.min(offset + limit, count)} of {grouped(count)}
      <button
        aria-label="Next page"
        disabled={offset + limit >= count}
        onClick={() => change(offset + limit)}
      >
        <ChevronRight size={16} />
      </button>
    </div>
  );
}

function SavedImage({ id }: { id: string }) {
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let active = true;
    let src = "";
    desktop
      .runImage(id)
      .then((bytes) => {
        if (active) {
          src = URL.createObjectURL(new Blob([bytes], { type: "image/jpeg" }));
          setUrl(src);
        }
      })
      .catch(() => {
        if (active) setFailed(true);
      });
    return () => {
      active = false;
      if (src) URL.revokeObjectURL(src);
    };
  }, [id]);
  if (failed)
    return (
      <p>
        Image preview unavailable. Use the file list to locate the original.
      </p>
    );
  return url ? (
    <img
      className="savedImage"
      alt="Annotated recording"
      src={url}
      onError={() => setFailed(true)}
    />
  ) : null;
}

function RunInspector({ id }: { id: string }) {
  const [data, setData] = useState<Inspection | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let current = true;
    setLoading(true);
    setError("");
    desktop
      .getRun(id, offset)
      .then((next) => {
        if (current) setData(next);
      })
      .catch((e) => {
        if (current) setError(friendly(e));
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => {
      current = false;
    };
  }, [id, offset]);
  if (!data)
    return <p role={error ? "alert" : "status"}>{error || "Reading run…"}</p>;
  const { run: r, events, event_count: count } = data;
  const s = r.settings;
  const metrics = [
    ["Frames", grouped(r.frames)],
    ["Peak objects", grouped(r.peak)],
    ["Dropped", grouped(r.dropped)],
    ["Elapsed", r.seconds == null ? "—" : r.seconds.toFixed(2) + " s"],
    ["Mean processing", r.mean_ms == null ? "—" : r.mean_ms.toFixed(1) + " ms"],
    ["Device setting", s.device?.toUpperCase() || "—"],
  ];
  const classes = Object.entries(r.class_peaks).sort((a, b) => b[1] - a[1]);
  const directions =
    s.line === "horizontal"
      ? ["up", "down"]
      : s.line === "vertical"
        ? ["left", "right"]
        : Object.keys(r.crossings ?? {});
  return (
    <div className="inspection">
      <div className="libraryRow">
        <div>
          <h2>
            {s.feed && "Feed " + s.feed + " · "}
            {sources[s.source_type]}
            {r.inferred_source ? " (inferred)" : ""} · {time(id)}
          </h2>
          <p>
            {date(id)} · {status(r.status)}
          </p>
        </div>
        <button
          className="open"
          onClick={() =>
            desktop.openRun(id).catch((e) => setError(friendly(e)))
          }
        >
          <FolderOpen size={16} />
          Open folder
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {r.warnings.map((w) => (
        <p className="notice" key={w}>
          <CircleAlert size={15} />
          {w}
        </p>
      ))}
      {r.files.some(
        (f) =>
          f.name === "image.jpg" && f.bytes > 0 && f.bytes <= 32 * 1024 * 1024,
      ) && <SavedImage id={id} />}
      <dl>
        {metrics.map(([name, value]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <h3>Detection settings</h3>
      <p>
        {[
          s.model,
          s.simulation && "Simulation · " + s.simulation,
          s.size && s.size + " px",
          s.confidence != null
            ? Math.round(s.confidence * 100) + "% confidence"
            : null,
          s.people ? "People only" : null,
          s.track ? "ByteTrack" : null,
          s.line &&
            s.line +
              " line" +
              (s.position != null
                ? " at " + Math.round(s.position * 100) + "%"
                : ""),
        ]
          .filter(Boolean)
          .join(" · ") || "Settings unavailable"}
      </p>
      {classes.length > 0 && (
        <>
          <h3>Peak detections per frame</h3>
          <div className="peaks">
            {classes.map(([label, n]) => (
              <span key={label}>
                {label} <b>{grouped(n)}</b>
              </span>
            ))}
          </div>
        </>
      )}
      {(directions.length > 0 || count > 0) && (
        <>
          <h3>Line crossings</h3>
          <div className="peaks">
            {directions.map((d) => (
              <span key={d}>
                {d} <b>{grouped(r.crossings?.[d] ?? 0)}</b>
              </span>
            ))}
          </div>
          {count > 0 && (
            <>
              <div className="libraryRow">
                <p>
                  {grouped(count)} recorded {count === 1 ? "event" : "events"}
                </p>
                <Pager
                  offset={offset}
                  count={count}
                  limit={20}
                  change={setOffset}
                />
              </div>
              <table aria-label="Crossing events" aria-busy={loading}>
                <thead>
                  <tr>
                    <th>Frame</th>
                    <th>Track</th>
                    <th>Class</th>
                    <th>Direction</th>
                  </tr>
                </thead>
                <tbody>
                  {events.map((event, i) => (
                    <tr key={i}>
                      <td>{event.frame}</td>
                      <td>#{event.track_id}</td>
                      <td>{event.label}</td>
                      <td>{event.direction}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
      <h3>Files</h3>
      <p className="runId">{id}</p>
      {r.files.map((file) => (
        <button
          className="artifact"
          key={file.name}
          title="Show in File Explorer"
          onClick={() =>
            desktop.reveal(id, file.name).catch((e) => setError(friendly(e)))
          }
        >
          <FileText size={15} />
          {file.name}
          <span>{size(file.bytes)}</span>
          <ArrowUpRight size={15} />
        </button>
      ))}
    </div>
  );
}

export function RunLibrary({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [scan, setScan] = useState({ rebuild: false, version: 1 });
  const [ready, setReady] = useState(0);
  const [query, setQuery] = useState(blank);
  const [page, setPage] = useState<RunPage | null>(null);
  const [selected, setSelected] = useState("");
  const [error, setError] = useState("");
  const [scanning, setScanning] = useState(true);
  const [loading, setLoading] = useState(false);
  const invalid = !!query.end && query.start > query.end;
  useEffect(() => {
    const node = dialog.current!;
    node.showModal();
    node.querySelector("input")?.focus();
    return () => node.close();
  }, []);
  useEffect(() => {
    let current = true;
    setScanning(true);
    setError("");
    desktop
      .scanRuns(scan.rebuild)
      .then(() => {
        if (current) setReady(scan.version);
      })
      .catch((e) => {
        if (current) setError(friendly(e));
      })
      .finally(() => {
        if (current) setScanning(false);
      });
    return () => {
      current = false;
    };
  }, [scan]);
  useEffect(() => {
    if (ready !== scan.version || invalid) return;
    let active = true;
    setLoading(true);
    setError("");
    const timer = setTimeout(
      () => {
        desktop
          .listRuns({
            ...query,
            start: query.start.replaceAll("-", ""),
            end: query.end.replaceAll("-", ""),
          })
          .then((next) => {
            if (!active) return;
            setPage(next);
            setSelected((prev) =>
              next.rows.some((r) => r.id === prev)
                ? prev
                : (next.rows[0]?.id ?? ""),
            );
          })
          .catch((e) => {
            if (active) setError(friendly(e));
          })
          .finally(() => {
            if (active) setLoading(false);
          });
      },
      query.search ? 160 : 0,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query, ready, scan, invalid]);
  function filter(update: Partial<RunQuery>) {
    setQuery((prev) => ({ ...prev, offset: 0, ...update }));
  }
  function refresh(rebuild: boolean) {
    setQuery((prev) => ({ ...prev, offset: 0 }));
    setPage(null);
    setLoading(false);
    setScan((prev) => ({ version: prev.version + 1, rebuild }));
  }
  const filtered = !!(query.start || query.end || query.source || query.search);
  return (
    <dialog
      ref={dialog}
      aria-labelledby="libraryTitle"
      className="library"
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <div className="libraryRow libraryTitle">
        <h2 id="libraryTitle">
          <Archive size={21} />
          Saved runs
        </h2>
        <span role="status">
          {scanning
            ? "Indexing local folders…"
            : invalid
              ? ""
              : loading
                ? "Searching…"
                : page
                  ? grouped(page.count) + (page.count === 1 ? " run" : " runs")
                  : ""}
        </span>
        <div className="grow" />
        <button
          disabled={scanning}
          title="Read all logs again without changing recordings"
          onClick={() => refresh(true)}
        >
          Rebuild index
        </button>
        <button
          className="open"
          disabled={scanning}
          onClick={() => refresh(false)}
        >
          <RefreshCw size={15} />
          Refresh
        </button>
        <button aria-label="Close saved runs" onClick={onClose}>
          <X size={20} />
        </button>
      </div>
      <div className="filters">
        <label className="query">
          <Search size={16} />
          <input
            type="search"
            maxLength={100}
            aria-label="Search runs"
            value={query.search}
            placeholder="Class, model, status or run ID"
            onChange={(e) => filter({ search: e.target.value })}
          />
        </label>
        <select
          aria-label="Source"
          value={query.source}
          onChange={(e) => filter({ source: e.target.value })}
        >
          <option value="">All sources</option>
          {Object.entries(sources).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
        <label>
          From
          <input
            type="date"
            value={query.start}
            onChange={(e) => filter({ start: e.target.value })}
          />
        </label>
        <label>
          To
          <input
            type="date"
            value={query.end}
            onChange={(e) => filter({ end: e.target.value })}
          />
        </label>
        <button disabled={!filtered} onClick={() => setQuery(blank)}>
          Clear
        </button>
      </div>
      {invalid || error ? (
        <div role="alert" className="libraryMessage">
          {invalid ? "Choose an end date on or after the start date." : error}
        </div>
      ) : page && page.rows.length > 0 ? (
        <div className="libraryBody">
          <div className="records">
            <div
              className="recordList"
              aria-label="Saved recordings"
              aria-busy={loading}
            >
              {page.rows.map((item) => {
                const Icon =
                  item.source === "photo"
                    ? Image
                    : item.source === "video"
                      ? Film
                      : Camera;
                return (
                  <button
                    className="record"
                    key={item.id}
                    aria-pressed={item.id === selected}
                    onClick={() => setSelected(item.id)}
                  >
                    <Icon size={18} />
                    <span>
                      <strong>
                        {item.feed && "Feed " + item.feed + " · "}
                        {sources[item.source]} · {time(item.id)}
                      </strong>
                      <small>
                        {date(item.id)} · {grouped(item.frames)}{" "}
                        {item.frames === 1 ? "frame" : "frames"}
                      </small>
                    </span>
                    <span
                      className={
                        item.warning || item.status === "failed" ? "warn" : ""
                      }
                    >
                      {item.warning && <CircleAlert size={13} />}
                      {status(item.status)}
                    </span>
                  </button>
                );
              })}
            </div>
            <Pager
              offset={query.offset}
              count={page.count}
              limit={page.limit}
              change={(offset) => filter({ offset })}
            />
          </div>
          <div className="detailPane" key={selected}>
            {selected && <RunInspector id={selected} />}
          </div>
        </div>
      ) : (
        <div className="libraryMessage">
          {scanning || loading || !page
            ? "Loading runs…"
            : filtered
              ? "No runs match these filters."
              : "No saved runs yet. Enable Save run in Video or Live to keep a recording."}
        </div>
      )}
    </dialog>
  );
}
