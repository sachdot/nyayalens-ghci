import "@testing-library/jest-dom/vitest";
import { afterEach, vi } from "vitest";
import { cleanup } from "@testing-library/react";
afterEach(cleanup);
window.matchMedia = vi.fn().mockImplementation(() => ({
  matches: false,
  addEventListener() {},
  removeEventListener() {},
  addListener() {},
  removeListener() {},
}));
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
// jsdom has no layout engine. Supply a chart box only for unit tests.
for (const [key, size] of Object.entries({
  clientWidth: 640,
  clientHeight: 280,
})) {
  const original = Object.getOwnPropertyDescriptor(Element.prototype, key)?.get;
  Object.defineProperty(HTMLElement.prototype, key, {
    configurable: true,
    get(this: HTMLElement) {
      return this.classList.contains("recharts-responsive-container")
        ? size
        : original?.call(this);
    },
  });
}
window.scrollTo = vi.fn();
HTMLDialogElement.prototype.showModal = function () {
  this.setAttribute("open", "");
};
HTMLDialogElement.prototype.close = function () {
  this.removeAttribute("open");
};
