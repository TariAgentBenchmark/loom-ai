import { DEFAULT_UPSCALE_ENGINE, resolvePricingServiceKey } from "@/lib/processing";

describe("pattern pricing", () => {
  it.each([
    ["general", "extract_pattern_general_1_2img"],
    ["combined", "extract_pattern_combined"],
    ["combined_t2", "extract_pattern_combined_t2_2img"],
    ["denim", "extract_pattern_denim"],
  ])("quotes %s", (patternType, key) => {
    expect(resolvePricingServiceKey("extract_pattern", { patternType, numImages: 2 })).toBe(key);
  });

  it.each(["general2", "general_2", "fine", "positioning"])(
    "does not display the RunningHub price for removed mode %s",
    (patternType) => {
      expect(resolvePricingServiceKey("extract_pattern", { patternType })).not.toContain("general_1_");
    },
  );
});

describe("upscale pricing", () => {
  it("defaults to the remaining HD algorithm", () => {
    expect(DEFAULT_UPSCALE_ENGINE).toBe("runninghub_vr2");
    expect(resolvePricingServiceKey("upscale")).toBe("upscale_runninghub_vr2");
  });

  it("preserves the 4K algorithm price", () => {
    expect(resolvePricingServiceKey("upscale", {
      upscaleEngine: "runninghub_4k_ultra",
    })).toBe("upscale_runninghub_4k_ultra");
  });
});
