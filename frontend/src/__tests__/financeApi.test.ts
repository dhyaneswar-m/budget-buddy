import { describe, expect, it } from "vitest";
import { todayIsoIst } from "@/lib/financeApi";

describe("todayIsoIst", () => {
  it("returns a valid YYYY-MM-DD date string", () => {
    expect(todayIsoIst()).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});
