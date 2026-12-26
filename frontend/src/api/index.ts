// The api is one module to the app: tests replace its functions here
// (vi.spyOn), so the pages import from "@/api" and never from its files
// (eslint.config.js enforces it).
export * from "./account";
export * from "./alignments";
export * from "./assessments";
export * from "./batches";
export * from "./concepts";
export * from "./conversions";
export * from "./documents";
export * from "./exports";
export * from "./http";
export * from "./interpretation";
export * from "./jobs";
export * from "./lexicon";
export * from "./map";
export * from "./mem";
export * from "./occupations";
export * from "./placements";
export * from "./service";
export * from "./settling";
export * from "./sources";
export * from "./specifications";
export * from "./tree";
export * from "./values";
export * from "./rules";
export * from "./search";
export * from "./works";
