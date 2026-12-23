import { describe, expect, it } from "vitest";
import { formatDatesInText, formatInr, formatShortDate, parseRupeesToPaise } from "@/lib/format";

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

describe("formatShortDate", () => {
  it("formats current-year dates without year and prior-year dates with year", () => {
    expect(formatShortDate("2026-12-05", 2026)).toBe("Dec 5");
    expect(formatShortDate("2026-01-01", 2026)).toBe("Jan 1");
    expect(formatShortDate("2025-12-05", 2026)).toBe("Dec 5, 2025");
    expect(formatShortDate("2027-01-02", 2026)).toBe("Jan 2, 2027");
    expect(formatShortDate("", 2026)).toBe("");
    expect(formatShortDate("bad-date", 2026)).toBe("bad-date");
  });

  it("replaces embedded ISO dates inside prose without altering surrounding text", () => {
    expect(formatDatesInText("Calculated over 2026-12-01 to 2026-12-31.", 2026)).toBe(
      "Calculated over Dec 1 to Dec 31."
    );
    expect(formatDatesInText("Last paid 2025-11-05, next 2026-12-05", 2026)).toBe(
      "Last paid Nov 5, 2025, next Dec 5"
    );
  });
});
