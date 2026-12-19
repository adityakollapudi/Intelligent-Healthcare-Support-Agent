// IHSA 2.0 Phase 12: voice input (record → server transcription → check → send) and read-aloud.
import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "../../lib/errors";
import { apiError, authRoutes, chatAnswer, json, mockApi } from "../../test/fetch-mock";
import { renderSignedIn } from "../../test/render";
import { localVoices, voiceErrorFrom } from "./voice";

const STATUS = { available: true, engine: "local-whisper", languages: ["en", "hi", "te"], max_seconds: 60, max_audio_bytes: 4194304 };
const HEARD = { text: "What is my copay for a specialist visit?", language: "en", audio_ms: 2400, processing_ms: 900, engine: "local-whisper" };

class FakeRecorder {
  static isTypeSupported = (t: string) => t.startsWith("audio/webm");
  static last: FakeRecorder | null = null;
  state: "inactive" | "recording" = "inactive";
  mimeType = "audio/webm";
  ondataavailable: ((e: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  constructor() {
    FakeRecorder.last = this;
  }
  start() {
    this.state = "recording";
  }
  stop() {
    if (this.state === "inactive") return;
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob([new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1, 2, 3])], { type: "audio/webm" }) });
    this.onstop?.();
  }
}

const stopTrack = vi.fn();
function allowMicrophone(result: "ok" | "denied" = "ok") {
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: {
      getUserMedia: vi.fn(async () => {
        if (result === "denied") throw new DOMException("blocked", "NotAllowedError");
        return { getTracks: () => [{ stop: stopTrack }] };
      }),
    },
  });
}

function voice(name: string, lang: string, localService: boolean) {
  return { name, lang, localService, default: false, voiceURI: name } as SpeechSynthesisVoice;
}
const speakSpy = vi.fn();
function stubSpeech(voices: SpeechSynthesisVoice[]) {
  vi.stubGlobal("speechSynthesis", { getVoices: () => voices, speak: speakSpy, cancel: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn() });
  vi.stubGlobal(
    "SpeechSynthesisUtterance",
    class {
      text: string;
      voice: SpeechSynthesisVoice | null = null;
      lang = "";
      onend: (() => void) | null = null;
      onerror: (() => void) | null = null;
      constructor(text: string) {
        this.text = text;
      }
    },
  );
}

beforeEach(() => {
  speakSpy.mockReset();
  stopTrack.mockReset();
  window.localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

describe("voice helpers", () => {
  it("maps failures to plain reasons", () => {
    expect(voiceErrorFrom(new DOMException("x", "NotAllowedError"))).toBe("denied");
    expect(voiceErrorFrom(new DOMException("x", "NotFoundError"))).toBe("no_mic");
    expect(voiceErrorFrom(new ApiError({ kind: "http", status: 503, code: "SPEECH_UNAVAILABLE", message: "x" }))).toBe("unavailable");
    expect(voiceErrorFrom(new ApiError({ kind: "http", status: 429, code: "RATE_LIMITED", message: "x" }))).toBe("rate_limited");
    expect(voiceErrorFrom(new ApiError({ kind: "http", status: 422, code: "UNREADABLE_AUDIO", message: "x", details: [{ field: "file", issue: "EMPTY_AUDIO" }] }))).toBe("too_short");
    expect(voiceErrorFrom(new Error("boom"))).toBe("failed");
  });

  it("uses on-device voices only, never online ones", () => {
    stubSpeech([voice("Cloud English", "en-US", false), voice("Device English", "en-GB", true), voice("Device Hindi", "hi-IN", true)]);
    expect(localVoices("en").map((v) => v.name)).toEqual(["Device English"]);
    expect(localVoices("hi").map((v) => v.name)).toEqual(["Device Hindi"]);
    expect(localVoices("te")).toEqual([]);
  });
});

describe("voice input on the assistant screen", () => {
  it("puts what was heard in the message box to check, and sends nothing until Send", async () => {
    allowMicrophone();
    const { calls } = mockApi({
      ...authRoutes("MEMBER"),
      "GET /chat/speech": () => json(200, STATUS),
      "POST /chat/transcriptions": () => json(200, HEARD),
      "POST /chat": () => json(200, chatAnswer()),
    });
    const { user } = await renderSignedIn();
    await user.click(await screen.findByRole("button", { name: /Speak/ }));
    expect(await screen.findByText(/Listening… \d+s of 60s/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Stop" }));
    await waitFor(() => expect(screen.getByLabelText("Your question")).toHaveValue(HEARD.text));
    expect(screen.getByRole("note")).toHaveTextContent(/Check the text/);
    expect(stopTrack).toHaveBeenCalled(); // microphone released
    const upload = calls.find((c) => c.path === "/chat/transcriptions")!;
    expect(upload.method).toBe("POST");
    expect(calls.some((c) => c.path === "/chat")).toBe(false);

    await user.keyboard("{Enter}");
    await waitFor(() => expect(calls.filter((c) => c.path === "/chat")).toHaveLength(1));
    expect(calls.find((c) => c.path === "/chat")!.body).toMatchObject({ message: HEARD.text });
  });

  it("sends the selected chat language with the recording", async () => {
    allowMicrophone();
    let form: FormData | null = null;
    mockApi({
      ...authRoutes("MEMBER"),
      "GET /chat/speech": () => json(200, STATUS),
      "POST /chat/transcriptions": ({ init }) => {
        form = init.body as FormData;
        return json(200, { ...HEARD, language: "hi" });
      },
    });
    const { user } = await renderSignedIn();
    await user.selectOptions(await screen.findByLabelText("Language"), "hi");
    await user.click(await screen.findByRole("button", { name: /बोलें/ }));
    await user.click(await screen.findByRole("button", { name: "रोकें" }));
    await waitFor(() => expect(form).not.toBeNull());
    expect(form!.get("language")).toBe("hi");
    expect((form!.get("file") as File).name).toBe("voice.webm");
  });

  it("explains a blocked microphone and keeps typing available", async () => {
    allowMicrophone("denied");
    mockApi({ ...authRoutes("MEMBER"), "GET /chat/speech": () => json(200, STATUS) });
    const { user } = await renderSignedIn();
    await user.click(await screen.findByRole("button", { name: /Speak/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/Microphone access is blocked/);
    expect(screen.getByLabelText("Your question")).toBeEnabled();
  });

  it("says when the server can't transcribe", async () => {
    allowMicrophone();
    mockApi({
      ...authRoutes("MEMBER"),
      "GET /chat/speech": () => json(200, STATUS),
      "POST /chat/transcriptions": () => apiError(503, "SPEECH_UNAVAILABLE"),
    });
    const { user } = await renderSignedIn();
    await user.click(await screen.findByRole("button", { name: /Speak/ }));
    await user.click(await screen.findByRole("button", { name: "Stop" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/isn't available right now/);
    expect(screen.getByLabelText("Your question")).toHaveValue("");
  });

  it("hides the microphone when the server has no speech model", async () => {
    allowMicrophone();
    mockApi({ ...authRoutes("MEMBER"), "GET /chat/speech": () => json(200, { ...STATUS, available: false }) });
    await renderSignedIn();
    await screen.findByLabelText("Your question");
    await act(async () => undefined);
    expect(screen.queryByRole("button", { name: /Speak/ })).not.toBeInTheDocument();
  });

  it("hides the microphone when the browser can't record", async () => {
    const { calls } = mockApi({ ...authRoutes("MEMBER"), "GET /chat/speech": () => json(200, STATUS) });
    await renderSignedIn();
    await screen.findByLabelText("Your question");
    expect(screen.queryByRole("button", { name: /Speak/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path === "/chat/speech")).toBe(false);
  });
});

describe("read-aloud", () => {
  it("reads an answer with an on-device voice, and new answers when turned on", async () => {
    stubSpeech([voice("Device English", "en-US", true)]);
    mockApi({ ...authRoutes("MEMBER"), "POST /chat": () => json(200, chatAnswer()) });
    const { user } = await renderSignedIn();
    await user.click(screen.getByRole("button", { name: "Read answers aloud" }));
    expect(screen.getByRole("button", { name: "Read answers aloud" })).toHaveAttribute("aria-pressed", "true");
    await user.type(screen.getByLabelText("Your question"), "How many PT visits?");
    await user.keyboard("{Enter}");
    await screen.findAllByText(/20 visits per plan year/);
    await waitFor(() => expect(speakSpy).toHaveBeenCalledTimes(1));
    expect(speakSpy.mock.calls[0]![0].text).toMatch(/20 visits per plan year/);
    expect(window.localStorage.getItem("ihsa.speakAnswers")).toBe("1");
    // While it is being read, the answer's own button stops it; then it can be read again.
    await user.click(screen.getByRole("button", { name: "Stop reading" }));
    await user.click(screen.getByRole("button", { name: "Read aloud" }));
    expect(speakSpy).toHaveBeenCalledTimes(2);
  });

  it("does not replay an answer after visiting another page and coming back", async () => {
    stubSpeech([voice("Device English", "en-US", true)]);
    mockApi({ ...authRoutes("MEMBER"), "POST /chat": () => json(200, chatAnswer()) });
    const { user, navigate } = await renderSignedIn();
    await user.click(screen.getByRole("button", { name: "Read answers aloud" }));
    await user.type(screen.getByLabelText("Your question"), "How many PT visits?");
    await user.keyboard("{Enter}");
    await screen.findAllByText(/20 visits per plan year/);
    await waitFor(() => expect(speakSpy).toHaveBeenCalledTimes(1));
    navigate("/claims");
    await waitFor(() => expect(screen.queryByLabelText("Your question")).not.toBeInTheDocument());
    navigate("/chat");
    await screen.findAllByText(/20 visits per plan year/);
    expect(speakSpy).toHaveBeenCalledTimes(1);
  });

  it("offers no read-aloud when only online voices exist", async () => {
    stubSpeech([voice("Cloud English", "en-US", false)]);
    mockApi({ ...authRoutes("MEMBER"), "POST /chat": () => json(200, chatAnswer()) });
    const { user } = await renderSignedIn();
    await user.type(screen.getByLabelText("Your question"), "How many PT visits?");
    await user.keyboard("{Enter}");
    await screen.findAllByText(/20 visits per plan year/);
    expect(screen.queryByRole("button", { name: "Read aloud" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Read answers aloud" })).not.toBeInTheDocument();
  });
});
