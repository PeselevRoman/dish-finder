import { describe, expect, it } from "vitest";
import { photoView } from "./photo";

const full = {
  photo_url: "https://img.example/a.jpg",
  photo_credit: "Jane Doe",
  photo_credit_url: "https://example.com/jane",
};

describe("photoView", () => {
  it("returns src and credit for full valid fields", () => {
    expect(photoView(full)).toEqual({
      src: "https://img.example/a.jpg",
      credit: { text: "Jane Doe", href: "https://example.com/jane" },
      label: "Illustrative photo",
    });
  });
  it("handles null and undefined dish", () => {
    for (const d of [null, undefined]) {
      expect(photoView(d)).toEqual({ src: null, credit: null, label: "Illustrative photo" });
    }
  });
  it("treats empty strings as null", () => {
    const v = photoView({ photo_url: "", photo_credit: "", photo_credit_url: "" });
    expect(v.src).toBeNull();
    expect(v.credit).toBeNull();
  });
  it("rejects javascript: credit url", () => {
    const v = photoView({ ...full, photo_credit_url: "javascript:alert(1)" });
    expect(v.credit).toBeNull();
    expect(v.src).toBe(full.photo_url);
  });
  it("rejects http: photo url", () => {
    const v = photoView({ ...full, photo_url: "http://x/y.jpg" });
    expect(v.src).toBeNull();
    expect(v.credit).toBeNull();
  });
  it("rejects whitespace-only credit text", () => {
    expect(photoView({ ...full, photo_credit: "   " }).credit).toBeNull();
  });
  it("rejects http: credit url", () => {
    expect(photoView({ ...full, photo_credit_url: "http://example.com" }).credit).toBeNull();
  });
  it("trims credit text", () => {
    expect(photoView({ ...full, photo_credit: "  Jane  " }).credit?.text).toBe("Jane");
  });
});
