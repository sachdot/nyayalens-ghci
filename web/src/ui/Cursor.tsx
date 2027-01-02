import { useEffect, useRef } from "react";

const query = "(hover: hover) and (pointer: fine)";

/** A decorative pointer accent. The native cursor, selection and clicks are untouched. */
export function Cursor() {
  const dot = useRef<HTMLDivElement>(null),
    ring = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const fine = window.matchMedia?.(query).matches;
    const still = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    // Skip on low-core devices, where an extra animation loop is not worth it.
    if (!fine || still || (navigator.hardwareConcurrency ?? 8) < 4) return;
    let x = -100,
      y = -100,
      rx = x,
      ry = y,
      frame = 0;
    let magnet: HTMLElement | null = null;
    const calm = () => !!document.querySelector(".reduced, dialog[open]");
    function tick() {
      rx += (x - rx) * 0.2;
      ry += (y - ry) * 0.2;
      ring.current!.style.transform = `translate3d(${rx}px, ${ry}px, 0)`;
      // The loop stops once the ring has arrived, so an idle page costs nothing.
      frame =
        Math.abs(x - rx) + Math.abs(y - ry) > 0.2
          ? requestAnimationFrame(tick)
          : 0;
    }
    function release() {
      if (magnet) magnet.style.translate = "";
      magnet = null;
    }
    function move(e: PointerEvent) {
      if (e.pointerType !== "mouse") return;
      const hidden = calm();
      x = e.clientX;
      y = e.clientY;
      for (const el of [dot.current!, ring.current!])
        el.style.opacity = hidden ? "0" : "1";
      dot.current!.style.transform = `translate3d(${x}px, ${y}px, 0)`;
      const target = e.target as HTMLElement;
      const lens = !!target.closest?.("[data-lens]");
      ring.current!.classList.toggle("lens", lens);
      ring.current!.classList.toggle(
        "over",
        !lens && !!target.closest?.("a,button,summary,label"),
      );
      const next = hidden
        ? null
        : target.closest?.<HTMLElement>("[data-magnetic]");
      if (next !== magnet) release();
      if (next) {
        magnet = next;
        const b = next.getBoundingClientRect();
        next.style.translate = `${(x - b.left - b.width / 2) * 0.12}px ${(y - b.top - b.height / 2) * 0.18}px`;
      }
      if (!frame) frame = requestAnimationFrame(tick);
    }
    function leave() {
      release();
      for (const el of [dot.current!, ring.current!]) el.style.opacity = "0";
    }
    window.addEventListener("pointermove", move, { passive: true });
    document.documentElement.addEventListener("pointerleave", leave);
    return () => {
      cancelAnimationFrame(frame);
      release();
      window.removeEventListener("pointermove", move);
      document.documentElement.removeEventListener("pointerleave", leave);
    };
  }, []);
  return (
    <>
      <div ref={dot} className="cursorDot" aria-hidden="true" />
      <div ref={ring} className="cursorRing" aria-hidden="true" />
    </>
  );
}
