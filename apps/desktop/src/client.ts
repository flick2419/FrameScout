import { invoke } from "@tauri-apps/api/core";

export type Photo = { id: number; name: string; url: string; sample: boolean };
export type Selection = { id: number; name: string };
export type Settings = {
  model: string;
  confidence: number;
  people: boolean;
  device: string;
  size: number;
  mode: string;
  position: number;
  save: boolean;
};
export type Detection = {
  label: string;
  confidence: number;
  xyxy: number[];
  track_id?: number | null;
};
export type Result = {
  width: number;
  height: number;
  objects: Detection[];
  processing_ms: number | null;
  device?: string;
  frame?: number;
  dropped?: number;
  age_ms?: number | null;
  crossings?: Record<string, number>;
  run_id?: string | null;
};

export type Preview = { result: Result; url: string };

export function decodePreview(bytes: ArrayBuffer): Preview | null {
  if (!bytes.byteLength) return null;
  const view = new Uint8Array(bytes);
  const n = view.indexOf(10);
  if (n < 1 || n + 1 >= view.length) throw "invalid_response";
  const result: Result = JSON.parse(
    new TextDecoder().decode(view.subarray(0, n)),
  );
  const url = URL.createObjectURL(
    new Blob([view.subarray(n + 1)], { type: "image/jpeg" }),
  );
  return { result, url };
}

export type RunQuery = {
  search: string;
  source: string;
  start: string;
  end: string;
  offset: number;
};
export type RunItem = {
  feed?: string | null;
  id: string;
  source: string;
  model: string;
  status: string;
  frames: number | null;
  warning: boolean;
};
export type RunPage = { rows: RunItem[]; count: number; limit: number };
export type RunDetails = {
  id: string;
  status: string;
  inferred_source: boolean;
  frames: number | null;
  peak: number | null;
  mean_ms: number | null;
  seconds: number | null;
  dropped: number | null;
  crossings: Record<string, number> | null;
  class_peaks: Record<string, number>;
  files: { name: string; bytes: number }[];
  warnings: string[];
  settings: {
    source_type: string;
    simulation?: string | null;
    feed?: string | null;
    model: string;
    device: string;
    size: number | null;
    confidence: number | null;
    people: boolean | null;
    track: boolean | null;
    line: string | null;
    position: number | null;
  };
};
export type Inspection = {
  run: RunDetails;
  event_count: number;
  events: {
    frame: number;
    track_id: number;
    label: string;
    direction: string;
  }[];
};

export const desktop = {
  scanRuns: (rebuild: boolean) => invoke<void>("scan_runs", { rebuild }),
  listRuns: (query: RunQuery) => invoke<RunPage>("list_runs", { query }),
  getRun: (runId: string, offset: number) =>
    invoke<Inspection>("get_run", { runId, offset }),
  reveal: (runId: string, file: string) =>
    invoke<void>("open_run", { runId, file }),
  runImage: (runId: string) => invoke<ArrayBuffer>("run_image", { runId }),
  openVideo: () => invoke<Selection | null>("open_video"),
  simulator: (scenario: string, slot: number) =>
    invoke<Selection>("select_simulator", { scenario, slot }),
  camera: (address: string, slot: number) =>
    invoke<Selection>("select_camera", { address, slot }),
  openRun: (runId: string) => invoke<void>("open_run", { runId }),
  latest: async (session: string) =>
    decodePreview(await invoke<ArrayBuffer>("latest", { session })),
  async open(sample: boolean): Promise<Photo | null> {
    const selected = await invoke<{ id: number; name: string } | null>(
      "open_photo",
      { sample },
    );
    if (!selected) return null;
    const bytes = await invoke<ArrayBuffer>("preview", { id: selected.id });
    return { ...selected, sample, url: URL.createObjectURL(new Blob([bytes])) };
  },
  detect(id: number, session: string, settings: Settings) {
    return invoke<Result>("run_session", { id, session, settings });
  },
  cancel(session: string) {
    return invoke<void>("cancel", { session });
  },
};

export function friendly(error: unknown) {
  const messages: Record<string, string> = {
    library_database:
      "The index is locked or damaged. Close other instances and try again.",
    library_storage:
      "Can’t read the recording folders or write the local index. Check permissions and available space.",
    library_schema: "This index was created by a newer version of FrameScout.",
    bad_query: "Check the search and date range.",
    run_missing: "This file or run is unavailable. Refresh the library.",
    unreadable_video:
      "Choose a readable MP4, MOV, MKV, AVI, M4V or WebM video. Check the codec if decoding stopped early.",
    source_lost:
      "Camera unavailable or disconnected. Check permissions, camera number or stream address, then restart.",
    nano_disconnect:
      "Simulated USB disconnect after 10 frames. Select Street scene and start a fresh session.",
    nano_timeout:
      "Simulated timeout waiting for a frame header. Select Street scene to resume testing.",
    nano_partial:
      "Simulated short frame. The incomplete image was discarded. Select Street scene to retry.",
    invalid_camera:
      "Use a camera number from 0 to 99 or an RTSP, HTTP or HTTPS stream without embedded credentials.",
    cuda_unavailable:
      "CUDA could not start. Select CPU or check your NVIDIA driver and CUDA build of PyTorch.",
    cuda_memory:
      "GPU memory is full. Choose a smaller input size or switch to CPU.",
    output_failed:
      "Check the outputs folder, available disk space and write permissions.",
    interrupted:
      "FrameScout forced the worker to close after it stopped responding. If you were saving, check the run for incomplete files.",
    preview_failed: "A frame could not be encoded for preview.",
    unreadable_photo:
      "Choose a valid JPEG, PNG or WebP up to 32 MB and 40 megapixels.",
    source_changed: "The selected source changed. Open it again.",
    missing_model:
      "Weights missing. Download the selected checkpoint into the FrameScout folder.",
    worker_unavailable:
      "Python was not found. Check the project virtual environment.",
    worker_exited:
      "The detector closed unexpectedly. Check the Python installation and retry.",
    timeout: "The detector timed out. Try again or check the source.",
    source_busy:
      "This camera is already in use by the other feed. Choose a different source.",
    busy: "The previous session is still closing. Try again.",
    invalid_response: "The desktop and Python worker versions do not match.",
    bad_request: "Check your model and confidence settings.",
    inference_failed:
      "Detection failed. Check the model and Python dependencies.",
  };
  return (
    messages[String(error)] ??
    "Could not start detection. Open this workspace through the desktop launcher."
  );
}
