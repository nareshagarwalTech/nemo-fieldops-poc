import { expect, test } from "vitest";
import { plain } from "../src/shell/screens/Stack";

test("a record's text loses its marks and keeps its paragraphs and lists", () => {
  expect(plain("**Use** the `small`\nmodel.\n\n- one\n- two")).toEqual(["Use the small model.", "- one\n- two"]);
});
