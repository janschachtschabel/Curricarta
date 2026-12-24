import { describe, expect, it } from "vitest";

import { entryAddress, entryIri } from "@/alignmentWords";

describe("the address of an entry", () => {
  it("is its system's own, by https", () => {
    expect(entryAddress("wikidata", "http://www.wikidata.org/entity/Q900000001")).toBe("https://www.wikidata.org/entity/Q900000001");
    expect(entryAddress("gnd", "https://d-nb.info/gnd/900000001")).toBe("https://d-nb.info/gnd/900000001");
    expect(entryAddress("esco", "http://data.europa.eu/esco/skill/0")).toBe("https://data.europa.eu/esco/skill/0");
  });

  it.each([
    ["another host", "https://example.org/entity/Q1"],
    ["another system's host", "https://d-nb.info/gnd/1"],
    ["a host that only begins like it", "https://www.wikidata.org.example.org/entity/Q1"],
    ["a name before the host", "https://www.wikidata.org@example.org/entity/Q1"],
    ["a name before the right host", "https://someone@www.wikidata.org/entity/Q1"],
    ["another port", "https://www.wikidata.org:8443/entity/Q1"],
    ["a script", "javascript:alert(1)"],
    ["no address", "Q900000001"],
  ])("is none for %s", (_what, iri) => {
    expect(entryAddress("wikidata", iri)).toBeNull();
  });

  it("is made of an entry's id as the system names its entries", () => {
    expect(entryAddress("wikidata", entryIri("wikidata", "Q900000001"))).toBe("https://www.wikidata.org/entity/Q900000001");
    expect(entryAddress("gnd", entryIri("gnd", "900000001"))).toBe("https://d-nb.info/gnd/900000001");
    // an entry of ESCO is named by its IRI
    expect(entryIri("esco", "http://data.europa.eu/esco/skill/0")).toBe("http://data.europa.eu/esco/skill/0");
  });
});
