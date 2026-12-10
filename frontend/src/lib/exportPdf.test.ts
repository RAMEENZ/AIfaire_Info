import { describe, expect, it, vi, beforeEach } from "vitest";
import { imprimerBrief } from "./exportPdf";

describe("imprimerBrief", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("ouvre une fenêtre et écrit le contenu HTML du brief", () => {
    const printMock = vi.fn();
    const writeMock = vi.fn();
    const closeMock = vi.fn();
    const focusMock = vi.fn();
    const fakeWindow = {
      document: { write: writeMock, close: closeMock },
      print: printMock,
      focus: focusMock,
    };
    vi.spyOn(window, "open").mockReturnValue(fakeWindow as unknown as Window);

    vi.useFakeTimers();
    imprimerBrief("Brief du 9 décembre", "Alertes & vigilances\nUn test\n\nActualité générale\nAutre test");
    vi.advanceTimersByTime(300);
    vi.useRealTimers();

    expect(window.open).toHaveBeenCalledWith("", "_blank", "width=800,height=600");
    expect(writeMock).toHaveBeenCalled();
    const html = writeMock.mock.calls[0][0] as string;
    expect(html).toContain("Brief du 9 décembre");
    expect(html).toContain("Alertes &amp; vigilances");
    expect(html).toContain("Un test");
    expect(closeMock).toHaveBeenCalled();
    expect(focusMock).toHaveBeenCalled();
    expect(printMock).toHaveBeenCalled();
  });

  it("échappe le HTML dans le titre et le contenu", () => {
    const writeMock = vi.fn();
    const fakeWindow = {
      document: { write: writeMock, close: vi.fn() },
      print: vi.fn(),
      focus: vi.fn(),
    };
    vi.spyOn(window, "open").mockReturnValue(fakeWindow as unknown as Window);

    imprimerBrief("<script>alert(1)</script>", "<b>gras</b>");
    const html = writeMock.mock.calls[0][0] as string;
    expect(html).not.toContain("<script>");
    expect(html).toContain("&lt;script&gt;");
    expect(html).toContain("&lt;b&gt;");
  });

  it("ne plante pas si window.open renvoie null (popup bloquée)", () => {
    vi.spyOn(window, "open").mockReturnValue(null);
    expect(() => imprimerBrief("Test", "Contenu")).not.toThrow();
  });
});
