import { describe, expect, it } from "vitest";
import { formatNumber, indianGroup } from "./format";

describe("indianGroup", () => {
  it("groups in lakhs and crores", () => {
    expect(indianGroup(123456)).toBe("1,23,456");
    expect(indianGroup(999)).toBe("999");
    expect(indianGroup(1000)).toBe("1,000");
    expect(indianGroup(12345678)).toBe("1,23,45,678");
    expect(indianGroup(-1500)).toBe("-1,500");
  });
});

describe("formatNumber", () => {
  it("uses one decimal for km and km2", () => {
    expect(formatNumber(42.66, "km2")).toBe("42.7");
    expect(formatNumber(3.04, "km")).toBe("3.0");
  });
  it("rounds minutes and counts", () => {
    expect(formatNumber(12.4, "min")).toBe("12");
    expect(formatNumber(1234)).toBe("1,234");
    expect(formatNumber(null)).toBe("-");
  });
});