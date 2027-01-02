// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import App from "./App";
import {
  desktop,
  decodePreview,
  type Inspection,
  type RunPage,
} from "./client";
vi.mock("./client", async (load) => {
  const actual = await load<typeof import("./client")>();
  return {
    ...actual,
    desktop: {
      scanRuns: vi.fn(),
      listRuns: vi.fn(),
      getRun: vi.fn(),
      reveal: vi.fn(),
      runImage: vi.fn(),
      openVideo: vi.fn(),
      latest: vi.fn(),
      camera: vi.fn(),
      simulator: vi.fn(),
      openRun: vi.fn(),
      open: vi.fn(),
      detect: vi.fn(),
      cancel: vi.fn(),
    },
  };
});

beforeEach(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  // jsdom does not implement the native dialog methods.
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(() => {});
  vi.mocked(desktop.open).mockResolvedValue({
    id: 1,
    name: "sample.jpg",
    url: "blob:demo",
    sample: true,
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

async function load() {
  render(<App />);
  const img = await screen.findByAltText("sample.jpg");
  Object.defineProperties(img, {
    naturalWidth: { value: 1280 },
    naturalHeight: { value: 853 },
  });
  fireEvent.load(img);
  return screen.getByRole("button", { name: "Run detection" });
}

test("the example is identified and filtering only changes the overlay", async () => {
  await load();
  expect(screen.getByText("Example results")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /Car/ }));
  expect(screen.getByText("Showing car only")).toBeTruthy();
  expect(desktop.detect).not.toHaveBeenCalled();
});

test("settings invalidate the example and fresh inference can return zero boxes", async () => {
  const run = await load();
  fireEvent.click(screen.getByRole("switch"));
  expect(screen.queryByText("Example results")).toBeNull();
  vi.mocked(desktop.detect).mockResolvedValue({
    width: 1280,
    height: 853,
    objects: [],
    processing_ms: 30,
  });
  fireEvent.click(run);
  expect(await screen.findByText("No objects above threshold.")).toBeTruthy();
  expect(desktop.detect).toHaveBeenCalledWith(
    1,
    expect.any(String),
    expect.objectContaining({ people: true }),
  );
});

test("cancellation ignores a late result and retry works", async () => {
  const run = await load();
  let finish!: () => void;
  const output = { width: 1280, height: 853, objects: [], processing_ms: 30 };
  vi.mocked(desktop.detect)
    .mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finish = () => resolve(output);
        }),
    )
    .mockResolvedValue(output);
  fireEvent.click(run);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(desktop.cancel).toHaveBeenCalledOnce();
  finish();
  await waitFor(() => expect(screen.getByText("Cancelled")).toBeTruthy());
  fireEvent.click(screen.getByRole("button", { name: "Run detection" }));
  expect(await screen.findByText("Detection complete")).toBeTruthy();
});

test("a forced exit after Cancel is visible to the operator", async () => {
  const run = await load();
  let interrupt!: () => void;
  vi.mocked(desktop.detect).mockImplementationOnce(
    () =>
      new Promise((_, reject) => {
        interrupt = () => reject("interrupted");
      }),
  );
  fireEvent.click(run);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  interrupt();
  expect((await screen.findByRole("alert")).textContent).toContain(
    "forced the worker to close",
  );
  expect(screen.queryByText("Cancelled")).toBeNull();
  expect(screen.getByRole("button", { name: "Run detection" })).toBeTruthy();
});

const tracked = {
  width: 640,
  height: 480,
  objects: [
    { track_id: 37, label: "person", xyxy: [1, 2, 90, 200], confidence: 0.89 },
  ],
  frame: 42,
  processing_ms: 20,
  device: "cuda:0",
  crossings: { right: 5 },
  run_id: "20260102-000000-123456",
};
const button = (name: string) => screen.getByRole("button", { name });

test("video drains the final preview, shows IDs and opens the saved run", async () => {
  await load();
  fireEvent.click(button("Video"));
  vi.mocked(desktop.openVideo).mockResolvedValue({ id: 4, name: "movie.mp4" });
  fireEvent.click(button("Open video"));
  await screen.findByText("Video ready");
  fireEvent.change(screen.getByLabelText("Device"), {
    target: { value: "cuda" },
  });
  fireEvent.change(screen.getByLabelText("Tracking"), {
    target: { value: "vertical" },
  });
  fireEvent.change(screen.getByLabelText("Line position"), {
    target: { value: "35" },
  });
  fireEvent.click(screen.getByRole("switch", { name: "Save run" }));
  vi.mocked(desktop.latest)
    .mockResolvedValueOnce(null)
    .mockResolvedValueOnce({ url: "blob:final", result: tracked });
  vi.mocked(desktop.detect).mockResolvedValue(tracked);
  vi.mocked(desktop.openRun).mockResolvedValue();
  fireEvent.click(button("Run detection"));
  await screen.findByText("Video complete");
  expect(desktop.detect).toHaveBeenCalledWith(
    4,
    expect.any(String),
    expect.objectContaining({
      device: "cuda",
      mode: "vertical",
      position: 0.35,
      save: true,
    }),
  );
  expect(screen.getByText(/#37 person/)).toBeTruthy();
  expect(screen.getByText("5")).toBeTruthy();
  expect(screen.getByText("42")).toBeTruthy();
  fireEvent.click(button("Open run"));
  expect(desktop.openRun).toHaveBeenCalledWith(tracked.run_id);
  fireEvent.click(button("Photo"));
  await screen.findByText("Example results");
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:final");
});

test("live network source is opt-in and keeps the last frame on stop", async () => {
  await load();
  fireEvent.click(button("Live"));
  expect(desktop.camera).not.toHaveBeenCalled();
  expect(screen.getByLabelText("Camera index")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Camera type"), {
    target: { value: "network" },
  });
  fireEvent.change(screen.getByLabelText("Stream URL"), {
    target: { value: "rtsp://camera.local/live" },
  });
  vi.mocked(desktop.camera).mockResolvedValue({
    id: 5,
    name: "Network stream",
  });
  vi.mocked(desktop.latest)
    .mockResolvedValueOnce({
      url: "blob:live",
      result: { ...tracked, run_id: null, dropped: 18, age_ms: 84 },
    })
    .mockResolvedValue(null);
  let stop!: () => void;
  vi.mocked(desktop.detect).mockImplementation(
    () =>
      new Promise((_, reject) => {
        stop = () => reject("stopped");
      }),
  );
  fireEvent.click(button("Start camera"));
  await screen.findByText("84 ms");
  expect(desktop.camera).toHaveBeenCalledWith("rtsp://camera.local/live", 0);
  expect(desktop.detect).toHaveBeenCalledWith(
    5,
    expect.any(String),
    expect.objectContaining({ mode: "track", save: false }),
  );
  fireEvent.click(button("Stop"));
  expect(desktop.cancel).toHaveBeenCalledOnce();
  stop();
  await screen.findByText("Stopped");
  expect(screen.getByText("18")).toBeTruthy();
  expect(screen.getByAltText("Network stream")).toBeTruthy();
});

test("binary preview reads one JSON header and preserves newlines inside JPEG data", () => {
  const blob = vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:test");
  const header = new TextEncoder().encode(JSON.stringify(tracked) + "\n");
  const raw = new Uint8Array([...header, 255, 216, 10, 255, 217]);
  expect(decodePreview(raw.buffer)).toEqual({
    url: "blob:test",
    result: tracked,
  });
  expect(blob.mock.calls[0][0]).toMatchObject({ size: 5, type: "image/jpeg" });
  expect(decodePreview(new ArrayBuffer(0))).toBeNull();
});

test("a lost feed preserves its preview and a restart starts a fresh session", async () => {
  await load();
  fireEvent.click(button("Live"));
  vi.mocked(desktop.camera).mockResolvedValue({ id: 7, name: "Camera 0" });
  vi.mocked(desktop.latest)
    .mockResolvedValueOnce({
      url: "blob:last",
      result: { ...tracked, run_id: null },
    })
    .mockResolvedValue(null);
  vi.mocked(desktop.detect)
    .mockRejectedValueOnce("source_lost")
    .mockRejectedValueOnce("cuda_unavailable");
  fireEvent.click(button("Start camera"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "disconnected",
  );
  expect(screen.getByAltText("Camera 0")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Device"), {
    target: { value: "cuda" },
  });
  fireEvent.click(button("Start camera"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Select CPU",
  );
  const calls = vi.mocked(desktop.detect).mock.calls;
  expect(calls[0][1]).not.toEqual(calls[1][1]);
  expect(screen.queryByAltText("Camera 0")).toBeNull();
});

const runId = "20261230-135333-737597";
const runPage: RunPage = {
  rows: [
    {
      id: runId,
      source: "video",
      model: "yolo26n.pt",
      frames: 42,
      warning: false,
      status: "completed",
    },
  ],
  count: 1,
  limit: 40,
};
const inspection: Inspection = {
  run: {
    id: runId,
    status: "completed",
    settings: {
      model: "yolo26n.pt",
      source_type: "video",
      size: 640,
      device: "auto",
      confidence: 0.25,
      people: true,
      track: true,
      line: "vertical",
      position: 0.5,
    },
    inferred_source: false,
    frames: 42,
    mean_ms: 10,
    peak: 18,
    dropped: 0,
    seconds: 12,
    crossings: { right: 5 },
    class_peaks: { person: 18 },
    files: [{ name: "video.mp4", bytes: 2048 }],
    warnings: [],
  },
  events: [{ frame: 3, track_id: 47, label: "person", direction: "right" }],
  event_count: 1,
};

async function library() {
  await load();
  vi.mocked(desktop.scanRuns).mockResolvedValue();
  vi.mocked(desktop.listRuns).mockResolvedValue(runPage);
  vi.mocked(desktop.getRun).mockResolvedValue(inspection);
  vi.mocked(desktop.reveal).mockResolvedValue();
  fireEvent.click(button("Saved runs"));
  await screen.findByText("#47");
}
test("library shows totals, scopes file selection and leaves the current photo intact", async () => {
  await library();
  expect(desktop.scanRuns).toHaveBeenCalledWith(false);
  expect(desktop.getRun).toHaveBeenCalledWith(runId, 0);
  expect(screen.getByText("Line crossings")).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: /video.mp4/ }));
  expect(desktop.reveal).toHaveBeenCalledWith(runId, "video.mp4");
  fireEvent.click(button("Rebuild index"));
  await waitFor(() => expect(desktop.getRun).toHaveBeenCalledTimes(2));
  expect(desktop.scanRuns).toHaveBeenLastCalledWith(true);
  fireEvent.click(button("Close saved runs"));
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("Example results")).toBeTruthy();
  expect(desktop.open).toHaveBeenCalledTimes(1);
});
test("library filters use inclusive dates, reject reversed dates and clear empty results", async () => {
  await library();
  fireEvent.change(screen.getByLabelText("From"), {
    target: { value: "2026-12-30" },
  });
  fireEvent.change(screen.getByLabelText("To"), {
    target: { value: "2026-12-29" },
  });
  expect(screen.getByRole("alert").textContent).toContain("end date");
  vi.mocked(desktop.listRuns).mockResolvedValue({
    ...runPage,
    count: 0,
    rows: [],
  });
  fireEvent.change(screen.getByLabelText("Source"), {
    target: { value: "network" },
  });
  fireEvent.change(screen.getByLabelText("Search runs"), {
    target: { value: "car" },
  });
  fireEvent.change(screen.getByLabelText("To"), {
    target: { value: "2026-12-30" },
  });
  await screen.findByText("No runs match these filters.");
  expect(desktop.listRuns).toHaveBeenLastCalledWith({
    source: "network",
    start: "20261230",
    end: "20261230",
    search: "car",
    offset: 0,
  });
  vi.mocked(desktop.listRuns).mockResolvedValue(runPage);
  fireEvent.click(button("Clear"));
  await screen.findByText("#47");
});
test("a locked index can be retried without losing the viewer", async () => {
  await load();
  vi.mocked(desktop.scanRuns)
    .mockRejectedValueOnce("library_database")
    .mockResolvedValue();
  vi.mocked(desktop.listRuns).mockResolvedValue({
    ...runPage,
    rows: [],
    count: 0,
  });
  fireEvent.click(button("Saved runs"));
  expect((await screen.findByRole("alert")).textContent).toContain("locked");
  fireEvent.click(button("Refresh"));
  await screen.findByText(/No saved runs yet/);
});

test("Nano simulator can recover from a simulated disconnect without using a camera", async () => {
  await load();
  fireEvent.click(button("Live"));
  fireEvent.change(screen.getByLabelText("Camera type"), {
    target: { value: "simulator" },
  });
  expect(screen.getByText(/No hardware needed/)).toBeTruthy();
  fireEvent.click(screen.getByRole("switch", { name: "Save run" }));
  fireEvent.change(screen.getByLabelText("Simulation scenario"), {
    target: { value: "disconnect" },
  });
  expect(screen.getByText(/10 frames/)).toBeTruthy();
  vi.mocked(desktop.simulator).mockResolvedValue({
    id: 12,
    name: "Nano simulator",
  });
  vi.mocked(desktop.latest)
    .mockResolvedValueOnce({
      url: "blob:sim",
      result: { ...tracked, width: 160, height: 120, frame: 10, run_id: null },
    })
    .mockResolvedValue(null);
  vi.mocked(desktop.detect)
    .mockRejectedValueOnce("nano_disconnect")
    .mockRejectedValueOnce("stopped");
  fireEvent.click(button("Start simulator"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Simulated USB disconnect",
  );
  expect(desktop.simulator).toHaveBeenCalledWith("disconnect", 0);
  expect(desktop.detect).toHaveBeenCalledWith(
    12,
    expect.any(String),
    expect.objectContaining({ save: false }),
  );
  expect(screen.getByAltText("Simulated Nano camera")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Simulation scenario"), {
    target: { value: "street" },
  });
  fireEvent.click(button("Start simulator"));
  await screen.findByText("Stopped");
  expect(desktop.simulator).toHaveBeenLastCalledWith("street", 0);
  expect(desktop.camera).not.toHaveBeenCalled();
  expect(vi.mocked(desktop.detect).mock.calls[0][1]).not.toBe(
    vi.mocked(desktop.detect).mock.calls[1][1],
  );
});

test("dual feeds isolate source selection, failure, settings and stop", async () => {
  await load();
  fireEvent.click(button("Live"));
  fireEvent.change(screen.getByLabelText("Camera type"), {
    target: { value: "simulator" },
  });
  fireEvent.change(screen.getByLabelText("Simulation scenario"), {
    target: { value: "disconnect" },
  });
  fireEvent.click(button("Dual view"));
  const a = within(screen.getByRole("region", { name: "Feed A" }));
  const b = within(screen.getByRole("region", { name: "Feed B" }));
  fireEvent.click(b.getByText("Settings & counts"));
  fireEvent.click(b.getByRole("switch", { name: "Save run" }));
  fireEvent.change(b.getByLabelText("Tracking"), {
    target: { value: "vertical" },
  });
  fireEvent.click(b.getByText("Done"));
  vi.mocked(desktop.simulator).mockImplementation(async (scenario, slot) => ({
    id: slot + 1,
    name: scenario,
  }));
  const jobs = new Map<
    number,
    { session: string; fail: (reason: string) => void }
  >();
  vi.mocked(desktop.detect).mockImplementation(
    (id, session) =>
      new Promise((_, reject) => jobs.set(id, { session, fail: reject })),
  );
  const sent = new Set<string>();
  vi.mocked(desktop.latest).mockImplementation(async (session) => {
    if (sent.has(session)) return null;
    sent.add(session);
    const id = jobs.get(1)?.session === session ? 1 : 2;
    return {
      url: "blob:sample" + id,
      result: { ...tracked, frame: id === 1 ? 10 : 23, run_id: null },
    };
  });
  fireEvent.click(a.getByText("Start simulator"));
  fireEvent.click(b.getByText("Start simulator"));
  await a.findByText("10");
  await b.findByText("23");
  expect(desktop.simulator).toHaveBeenCalledWith("disconnect", 0);
  expect(desktop.simulator).toHaveBeenCalledWith("street", 1);
  expect(desktop.detect).toHaveBeenCalledWith(
    1,
    expect.any(String),
    expect.objectContaining({ save: false, mode: "track" }),
  );
  expect(desktop.detect).toHaveBeenCalledWith(
    2,
    expect.any(String),
    expect.objectContaining({ save: true, mode: "vertical" }),
  );
  expect(jobs.get(1)?.session).not.toEqual(jobs.get(2)?.session);
  jobs.get(1)!.fail("nano_disconnect");
  await a.findByRole("alert");
  expect(b.queryByRole("alert")).toBeNull();
  expect(b.getByText("23")).toBeTruthy();
  expect(button("Single feed").hasAttribute("disabled")).toBe(true);
  expect(button("Photo").hasAttribute("disabled")).toBe(true);
  fireEvent.click(b.getByText("Stop"));
  expect(desktop.cancel).toHaveBeenCalledWith(jobs.get(2)!.session);
  expect(desktop.cancel).toHaveBeenCalledTimes(1);
  jobs.get(2)!.fail("stopped");
  await b.findByText("Stopped");
  fireEvent.click(button("Single feed"));
  expect(screen.queryByRole("region", { name: "Feed B" })).toBeNull();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:sample2");
  expect(screen.getByText("10")).toBeTruthy();
});
