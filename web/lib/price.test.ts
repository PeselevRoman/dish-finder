import { describe, expect, it } from "vitest";
import { formatPrice } from "./price";

describe("formatPrice", () => {
  it("shows whole shekels with the shekel sign", () => {
    expect(formatPrice(108)).toBe("₪108");
    expect(formatPrice(25)).toBe("₪25");
  });
  it("rounds a price that carries decimals", () => {
    expect(formatPrice(45.5)).toBe("₪46");
    expect(formatPrice(45.4)).toBe("₪45");
  });
});
