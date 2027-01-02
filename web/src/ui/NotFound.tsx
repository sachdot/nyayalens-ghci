import { Link } from "react-router-dom";
import { Empty, useWorkspace } from "./shared";

export function NotFound() {
  const { url } = useWorkspace();
  return (
    <div className="notFound">
      <svg viewBox="0 0 240 160" aria-hidden="true" fill="none">
        <circle cx="106" cy="72" r="54" stroke="var(--terracotta)" strokeWidth="2" />
        <circle cx="106" cy="72" r="62" stroke="var(--gold)" />
        <path d="M150 116l46 34" stroke="var(--umber)" strokeWidth="7" strokeLinecap="round" />
        <path
          d="M72 60h68M72 76h30m18 0h20M72 92h52"
          stroke="var(--beige)"
          strokeWidth="5"
          strokeLinecap="round"
        />
      </svg>
      <Empty title="404 · Page not found">
        <p>Nothing was recorded at this address.</p>
        <div className="line">
          <Link className="button primary" to={url("/dashboard")}>
            Return to overview
          </Link>
          <Link className="button" to="/">
            Go to the introduction
          </Link>
        </div>
      </Empty>
    </div>
  );
}
