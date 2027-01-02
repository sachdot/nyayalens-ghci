import { useEffect, useRef, useState, type ReactNode } from "react";

/** Reveals its content once when it scrolls into view. Visible at once where that is unsupported. */
export function Reveal({
  children,
  className = "",
  delay = 0,
}: {
  children: ReactNode;
  className?: string;
  delay?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [seen, set] = useState(typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (seen) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) set(true);
      },
      { rootMargin: "0px 0px -8% 0px" },
    );
    observer.observe(ref.current!);
    return () => observer.disconnect();
  }, [seen]);
  return (
    <div
      ref={ref}
      className={"reveal " + (seen ? "seen " : "") + className}
      style={{ transitionDelay: delay + "ms" }}
    >
      {children}
    </div>
  );
}
