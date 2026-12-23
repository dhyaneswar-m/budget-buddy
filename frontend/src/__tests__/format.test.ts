import { describe, expect, it } from "vitest";
import { formatInr, parseRupeesToPaise } from "@/lib/format";

describe("formatInr", () => {
  it("formats Indian digit grouping without floating-point drift", () => {
    expect(formatInr(0)).toBe("₹0");
    expect(formatInr(9900)).toBe("₹99");
    expect(formatInr(100000)).toBe("₹1,000");
    expect(formatInr(12345600)).toBe("₹1,23,456");
    expect(formatInr(12345678900)).toBe("₹12,34,56,789");
    expect(formatInr(12345650)).toBe("₹1,23,456.50");
    expect(formatInr(-50005)).toBe("-₹500.05");
  });
});

describe("parseRupeesToPaise", () => {
  it("parses formatted INR strings to integer paise", () => {
    expect(parseRupeesToPaise("1,23,456")).toBe(12345600);
    expect(parseRupeesToPaise("₹450.50")).toBe(45050);
    expect(parseRupeesToPaise("99.5")).toBe(9950);
    expect(parseRupeesToPaise("abc")).toBeNull();
    expect(parseRupeesToPaise("-100")).toBeNull();
  });
});
