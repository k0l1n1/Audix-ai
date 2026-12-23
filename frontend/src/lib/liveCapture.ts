"use client";

/**
 * Browser microphone (+ optional tab/meeting audio) capture for live transcription.
 * - Captures raw PCM through an AudioWorklet, downsampled to 16 kHz Int16 mono.
 * - Records the whole session with MediaRecorder so it can be uploaded when the user stops.
 */
export type CaptureOptions = {
  deviceId?: string;
  includeSystemAudio?: boolean;
  onPcm: (pcm: Int16Array) => void;
  onLevel: (level: number) => void;
  onChunk?: (chunk: Blob) => void;
  onRecorderError?: (message: string) => void;
};

const TARGET_RATE = 16000;

function downsampleToInt16(input: Float32Array, inputRate: number): Int16Array {
  const ratio = inputRate / TARGET_RATE;
  const length = Math.max(1, Math.floor(input.length / ratio));
  const output = new Int16Array(length);
  for (let i = 0; i < length; i += 1) {
    const pos = i * ratio;
    const left = Math.floor(pos);
    const right = Math.min(left + 1, input.length - 1);
    const frac = pos - left;
    const sample = input[left] * (1 - frac) + input[right] * frac;
    const clamped = Math.max(-1, Math.min(1, sample));
    output[i] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
  }
  return output;
}

export function pickRecorderMime(): string {
  if (typeof MediaRecorder === "undefined") return "";
  const candidates = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  for (const mime of candidates) {
    if (MediaRecorder.isTypeSupported(mime)) return mime;
  }
  return "";
}

export class LiveCapture {
  private options: CaptureOptions;
  private stream: MediaStream | null = null;
  private displayStream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private displaySource: MediaStreamAudioSourceNode | null = null;
  private mixedDestination: MediaStreamAudioDestinationNode | null = null;
  private worklet: AudioWorkletNode | null = null;
  private sink: GainNode | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private paused = false;
  private trackEndedHandler: (() => void) | null = null;
  mimeType = "";
  recorderMime = "";

  constructor(options: CaptureOptions) {
    this.options = options;
  }

  static isSupported(): boolean {
    return (
      typeof window !== "undefined" &&
      typeof navigator !== "undefined" &&
      !!navigator.mediaDevices?.getUserMedia &&
      typeof AudioContext !== "undefined"
    );
  }

  static isDisplayAudioSupported(): boolean {
    return typeof navigator !== "undefined" && !!navigator.mediaDevices?.getDisplayMedia;
  }

  static async listMicrophones(): Promise<MediaDeviceInfo[]> {
    if (!navigator.mediaDevices?.enumerateDevices) return [];
    const devices = await navigator.mediaDevices.enumerateDevices();
    return devices.filter((d) => d.kind === "audioinput");
  }

  async start(): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: this.options.deviceId ? { exact: this.options.deviceId } : undefined,
        echoCancellation: true,
        noiseSuppression: true,
        channelCount: 1,
      },
    });
    const track = this.stream.getAudioTracks()[0];
    this.mimeType = track?.label || "microphone";
    if (track) {
      this.trackEndedHandler = () => this.options.onRecorderError?.("The microphone disconnected.");
      track.addEventListener("ended", this.trackEndedHandler);
    }

    if (this.options.includeSystemAudio && navigator.mediaDevices?.getDisplayMedia) {
      try {
        const display = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true });
        display.getVideoTracks().forEach((vt) => vt.stop());
        if (display.getAudioTracks().length > 0) {
          this.displayStream = display;
          this.mimeType = `${this.mimeType} + tab audio`;
        } else {
          display.getTracks().forEach((t) => t.stop());
          this.options.onRecorderError?.("No tab/system audio track was shared; recording microphone only.");
        }
      } catch {
        this.options.onRecorderError?.("Tab/system audio sharing was cancelled; recording microphone only.");
      }
    }

    this.context = new AudioContext();
    await this.context.audioWorklet.addModule("/pcm-worklet.js");
    this.source = this.context.createMediaStreamSource(this.stream);
    this.worklet = new AudioWorkletNode(this.context, "pcm-processor");
    this.sink = this.context.createGain();
    this.sink.gain.value = 0;

    let recordStream: MediaStream = this.stream;
    if (this.displayStream) {
      this.displaySource = this.context.createMediaStreamSource(this.displayStream);
      this.mixedDestination = this.context.createMediaStreamDestination();
      this.source.connect(this.mixedDestination);
      this.displaySource.connect(this.mixedDestination);
      this.displaySource.connect(this.worklet);
      recordStream = this.mixedDestination.stream;
    }

    this.source.connect(this.worklet);
    this.worklet.connect(this.sink);
    this.sink.connect(this.context.destination);

    // Full-session recorder for upload after stop.
    this.recorderMime = pickRecorderMime();
    try {
      this.recorder = this.recorderMime
        ? new MediaRecorder(recordStream, { mimeType: this.recorderMime })
        : new MediaRecorder(recordStream);
      this.recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          this.chunks.push(event.data);
          this.options.onChunk?.(event.data);
        }
      };
      this.recorder.start(2000);
    } catch {
      this.recorder = null;
      this.options.onRecorderError?.("This browser cannot record audio for upload. Live text still works.");
    }

    const sampleRate = this.context.sampleRate;
    this.worklet.port.onmessage = (event: MessageEvent<Float32Array>) => {
      if (this.paused) return;
      const floatData = event.data;
      let sum = 0;
      for (let i = 0; i < floatData.length; i += 1) sum += floatData[i] * floatData[i];
      const rms = Math.sqrt(sum / Math.max(1, floatData.length));
      this.options.onLevel(Math.min(1, rms * 3.2));
      this.options.onPcm(downsampleToInt16(floatData, sampleRate));
    };
  }

  pause() {
    if (this.paused) return;
    this.paused = true;
    if (this.recorder?.state === "recording") this.recorder.pause();
    void this.context?.suspend();
    this.options.onLevel(0);
  }

  resume() {
    if (!this.paused) return;
    this.paused = false;
    if (this.recorder?.state === "paused") this.recorder.resume();
    void this.context?.resume();
  }

  get isPaused(): boolean {
    return this.paused;
  }

  /** Stops capture and returns the full-session recording, if the browser produced one. */
  async stop(): Promise<Blob | null> {
    const blob = await new Promise<Blob | null>((resolve) => {
      const recorder = this.recorder;
      if (!recorder || recorder.state === "inactive") {
        resolve(this.chunks.length ? new Blob(this.chunks, { type: this.recorderMime || "audio/webm" }) : null);
        return;
      }
      const finish = () => {
        resolve(this.chunks.length ? new Blob(this.chunks, { type: this.recorderMime || "audio/webm" }) : null);
      };
      recorder.onstop = finish;
      recorder.onerror = finish;
      try {
        recorder.stop();
      } catch {
        finish();
      }
    });

    const track = this.stream?.getAudioTracks()[0];
    if (track && this.trackEndedHandler) track.removeEventListener("ended", this.trackEndedHandler);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.displayStream?.getTracks().forEach((t) => t.stop());
    if (this.worklet) this.worklet.port.onmessage = null;
    try {
      await this.context?.close();
    } catch {
      // ignore
    }
    this.stream = null;
    this.displayStream = null;
    this.context = null;
    this.recorder = null;
    this.source = null;
    this.displaySource = null;
    this.mixedDestination = null;
    this.worklet = null;
    this.sink = null;
    return blob;
  }

  /** Release resources without producing a recording (e.g. cancel). */
  async cancel(): Promise<void> {
    await this.stop();
  }
}
