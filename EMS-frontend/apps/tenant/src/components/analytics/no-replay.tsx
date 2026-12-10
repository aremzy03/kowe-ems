import type { ReactNode } from "react";

/**
 * Keeps a page out of PostHog session replay (playbook D10). The subtree is
 * never recorded; replays show a blank block. `contents` keeps the wrapper
 * out of layout. Second layer: the project's replay URL blocklist.
 */
export function NoReplay({ children }: { children: ReactNode }) {
  return <div className="ph-no-capture contents">{children}</div>;
}
