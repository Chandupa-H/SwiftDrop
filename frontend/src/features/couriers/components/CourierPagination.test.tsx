import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CourierPagination, useCourierPage } from "./CourierPagination";

function List({ count, filter }: { count: number; filter: string }) {
  const result = useCourierPage(Array.from({ length: count }, (_, index) => index + 1), filter);
  return <><p>{result.items.join(",")}</p><CourierPagination {...result} label="Deliveries" /></>;
}

describe("courier list pagination", () => {
  it("keeps a valid page during updates and starts on page one for a new filter", () => {
    const view = render(<List count={13} filter="all" />);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("7,8,9,10,11,12")).toBeInTheDocument();
    view.rerender(<List count={14} filter="all" />);
    expect(screen.getByText("Page 2 of 3")).toBeInTheDocument();
    view.rerender(<List count={7} filter="pending" />);
    expect(screen.getByText("Page 1 of 2")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    view.rerender(<List count={5} filter="pending" />);
    expect(screen.getByText("1,2,3,4,5")).toBeInTheDocument();
    expect(screen.queryByRole("navigation")).toBeNull();
  });
});
