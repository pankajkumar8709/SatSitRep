import { describe, expect, it } from "vitest";
import en from "./en.json";
import hi from "./hi.json";

describe("i18n", () => {
  it("has the same keys in English and Hindi", () => {
    expect(Object.keys(hi).sort()).toEqual(Object.keys(en).sort());
  });
  it("has no empty strings", () => {
    for (const [k, v] of Object.entries({ ...en })) expect(v.length, k).toBeGreaterThan(0);
    for (const [k, v] of Object.entries({ ...hi })) expect(v.length, k).toBeGreaterThan(0);
  });
});