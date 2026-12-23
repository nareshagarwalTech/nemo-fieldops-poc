import * as Tooltip from "@radix-ui/react-tooltip";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Answer } from "../src/domains/fieldops/components/Answer";

describe("Answer", () => {
  it("renders each citation as a chip", () => {
    render(
      <Tooltip.Provider>
        <Answer text={"Alarm is 7.1 mm/s [MAN-CX400-VIB#s4] and trip 11 [MAN-CX400-VIB#s5]."} />
      </Tooltip.Provider>,
    );
    const chips = screen.getAllByTestId("citation-chip");
    expect(chips.map((c) => c.textContent)).toEqual(["MAN-CX400-VIB#s4", "MAN-CX400-VIB#s5"]);
  });
});
