// FR-04, NFR-05, DEC-90: friendly names, which never hide a model that has none.
import { expect, test } from "vitest";
import { aboutModel, modelName } from "./models";

test("gives an approved model a friendly name and one sentence", () => {
  expect(modelName("openai/gpt-oss-120b")).toBe("GPT-OSS 120B");
  expect(aboutModel("openai/gpt-oss-120b")).toMatch(/^An open .+ from OpenAI.+\.$/);
});

test.each(["synthetic/model-3", "openai/gpt-oss-20b", "toString", ""])(
  "shows the exact ID of a model that has no wording (%s)",
  (id) => {
    expect(modelName(id)).toBe(id);
    expect(aboutModel(id)).toBeNull();
  },
);
