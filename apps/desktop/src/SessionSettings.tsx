import { useId } from "react";
import { ChevronDown } from "lucide-react";
import type { Settings } from "./client";

type Props = {
  settings: Settings;
  change: (update: Partial<Settings>) => void;
  busy: boolean;
  streaming: boolean;
};

export function SessionSettings({ settings, change, busy, streaming }: Props) {
  const prefix = useId();
  return (
    <fieldset disabled={busy}>
      <label htmlFor={prefix + "model"}>Model</label>
      <div className="select">
        <select
          id={prefix + "model"}
          value={settings.model}
          onChange={(e) => change({ model: e.target.value })}
        >
          <option value="yolo26n">YOLO26n · Nano</option>
          <option value="yolo26s">YOLO26s · Small</option>
        </select>
        <ChevronDown size={16} />
      </div>
      <div className="pair">
        <label>
          Device
          <div className="select">
            <select
              value={settings.device}
              onChange={(e) => change({ device: e.target.value })}
            >
              <option value="auto">Auto</option>
              <option value="cpu">CPU</option>
              <option value="cuda">CUDA · GPU 0</option>
            </select>
            <ChevronDown size={16} />
          </div>
        </label>
        <label>
          Input size
          <div className="select">
            <select
              value={settings.size}
              onChange={(e) => change({ size: Number(e.target.value) })}
            >
              {[320, 480, 640, 960, 1280].map((n) => (
                <option key={n} value={n}>
                  {n} px
                </option>
              ))}
            </select>
            <ChevronDown size={16} />
          </div>
        </label>
      </div>
      {streaming && (
        <>
          <label htmlFor={prefix + "mode"}>Tracking</label>
          <div className="select">
            <select
              id={prefix + "mode"}
              value={settings.mode}
              onChange={(e) => change({ mode: e.target.value })}
            >
              <option value="detect">Detect only</option>
              <option value="track">ByteTrack · IDs</option>
              <option value="vertical">Count left / right</option>
              <option value="horizontal">Count up / down</option>
            </select>
            <ChevronDown size={16} />
          </div>
          {(settings.mode === "horizontal" || settings.mode === "vertical") && (
            <>
              <div className="flex items-center justify-between">
                <label htmlFor={prefix + "position"}>Line position</label>
                <output htmlFor={prefix + "position"}>
                  {Math.round(settings.position * 100)}%
                </output>
              </div>
              <input
                id={prefix + "position"}
                type="range"
                min="5"
                max="95"
                value={Math.round(settings.position * 100)}
                onChange={(e) =>
                  change({ position: Number(e.target.value) / 100 })
                }
              />
            </>
          )}
        </>
      )}
      <div className="flex items-center justify-between">
        <label htmlFor={prefix + "confidence"}>Confidence threshold</label>
        <output htmlFor={prefix + "confidence"}>
          {Math.round(settings.confidence * 100)}%
        </output>
      </div>
      <input
        id={prefix + "confidence"}
        type="range"
        min="5"
        max="95"
        step="5"
        value={Math.round(settings.confidence * 100)}
        onChange={(e) => change({ confidence: Number(e.target.value) / 100 })}
      />
      <label className="people flex items-center justify-between">
        People only
        <input
          type="checkbox"
          role="switch"
          checked={settings.people}
          onChange={(e) => change({ people: e.target.checked })}
        />
      </label>
      {streaming ? (
        <label className="people flex items-center justify-between">
          Save run
          <input
            type="checkbox"
            role="switch"
            checked={settings.save}
            onChange={(e) => change({ save: e.target.checked })}
          />
        </label>
      ) : (
        <button
          className="preset"
          onClick={() =>
            change({
              people: true,
              size: 640,
              confidence: 0.25,
              model: "yolo26s",
            })
          }
        >
          Use crowd preset
        </button>
      )}
    </fieldset>
  );
}
