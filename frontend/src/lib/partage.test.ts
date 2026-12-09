import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { partager } from "./partage";

const originalNavigator = globalThis.navigator;

function mockNavigator(overrides: { share?: unknown; clipboardWriteText?: unknown }) {
  const nav: Record<string, unknown> = { ...originalNavigator };
  if (overrides.share !== undefined || !("share" in overrides)) {
    nav.share = overrides.share;
  }
  if (overrides.clipboardWriteText !== undefined || !("clipboardWriteText" in overrides)) {
    nav.clipboard = { writeText: overrides.clipboardWriteText ?? vi.fn().mockResolvedValue(undefined) };
  }
  Object.defineProperty(globalThis, "navigator", { value: nav, configurable: true, writable: true });
}

describe("partager", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    Object.defineProperty(globalThis, "navigator", { value: originalNavigator, configurable: true, writable: true });
  });

  it("utilise navigator.share quand disponible et renvoie 'shared'", async () => {
    const shareMock = vi.fn().mockResolvedValue(undefined);
    mockNavigator({ share: shareMock });

    const result = await partager({ title: "Test", url: "https://example.fr" });
    expect(result).toBe("shared");
    expect(shareMock).toHaveBeenCalledWith({ title: "Test", url: "https://example.fr" });
  });

  it("retombe sur le presse-papiers si share échoue (non AbortError)", async () => {
    const shareMock = vi.fn().mockRejectedValue(new Error("Not allowed"));
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    mockNavigator({ share: shareMock, clipboardWriteText: writeTextMock });

    const result = await partager({ title: "Test", url: "https://example.fr" });
    expect(result).toBe("copied");
    expect(writeTextMock).toHaveBeenCalledWith("https://example.fr");
  });

  it("renvoie 'failed' si l'utilisateur annule (AbortError)", async () => {
    const abortErr = new Error("Share canceled");
    abortErr.name = "AbortError";
    const shareMock = vi.fn().mockRejectedValue(abortErr);
    mockNavigator({ share: shareMock });

    const result = await partager({ title: "Test", url: "https://example.fr" });
    expect(result).toBe("failed");
  });

  it("utilise le presse-papiers quand navigator.share n'existe pas", async () => {
    const writeTextMock = vi.fn().mockResolvedValue(undefined);
    mockNavigator({ share: undefined, clipboardWriteText: writeTextMock });

    const result = await partager({ title: "Test", url: "https://example.fr" });
    expect(result).toBe("copied");
  });

  it("renvoie 'failed' si la copie échoue aussi", async () => {
    const writeTextMock = vi.fn().mockRejectedValue(new Error("Denied"));
    mockNavigator({ share: undefined, clipboardWriteText: writeTextMock });

    const result = await partager({ title: "Test", url: "https://example.fr" });
    expect(result).toBe("failed");
  });
});
