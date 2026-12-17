import { describe, expect, it } from "vitest";
import { describeSource, numberCitations, type Source } from "./citations";

const A = "aaaaaaaa-1111-2222-3333-444444444444";
const B = "bbbbbbbb-1111-2222-3333-444444444444";
const SRC: Source[] = [
  { chunk_id: A, document: "msa.pdf", heading: "§6.1 Termination", page: 2 },
  { chunk_id: B, document: "msa.pdf", heading: null, page: null },
];

describe("numberCitations", () => {
  it("numbers by position in the sources list, repeats allowed", () => {
    expect(numberCitations(`x [chunk:${A}] y [chunk:${B}] z [chunk:${A}]`, SRC)).toBe("x [1] y [2] z [1]");
  });
  it("is case-insensitive and tolerates spaces inside the tag", () => {
    expect(numberCitations(`[CHUNK: ${A.toUpperCase()} ]`, SRC)).toBe("[1]");
  });
  it("leaves unknown ids visible so a bad citation is never hidden", () => {
    expect(numberCitations("a [chunk:ffffffff]", SRC)).toBe("a [chunk:ffffffff]");
  });
  it("leaves text without citations alone", () => {
    expect(numberCitations("plain [1] text", SRC)).toBe("plain [1] text");
  });
});

describe("describeSource", () => {
  it("joins document, clause and page, skipping what is missing", () => {
    expect(describeSource(SRC[0])).toBe("msa.pdf, §6.1 Termination, page 2");
    expect(describeSource(SRC[1])).toBe("msa.pdf");
  });
});
