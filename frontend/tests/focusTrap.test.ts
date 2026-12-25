import { expect, it } from "vitest";

import { focusablesIn } from "@/focusTrap";

it("counts what opens a list as a stop: Shift+Tab from the button after it would jump over it", () => {
  const box = document.createElement("div");
  box.innerHTML = "<details><summary>und 2 weitere</summary></details><button>Abbrechen</button>";
  expect(focusablesIn(box).map((one) => one.tagName)).toEqual(["SUMMARY", "BUTTON"]);
});
