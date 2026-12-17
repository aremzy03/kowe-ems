"use client";

import { useEffect, useRef } from "react";

type TurnstileApi = {
  render: (el: HTMLElement, options: Record<string, unknown>) => string;
  remove: (id: string) => void;
};

declare global {
  interface Window {
    turnstile?: TurnstileApi;
  }
}

const SCRIPT_SRC = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
let scriptPromise: Promise<void> | null = null;

function loadScript(): Promise<void> {
  if (window.turnstile) return Promise.resolve();
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const tag = document.createElement("script");
      tag.src = SCRIPT_SRC;
      tag.async = true;
      tag.onload = () => resolve();
      tag.onerror = () => {
        scriptPromise = null;
        reject(new Error("turnstile"));
      };
      document.head.appendChild(tag);
    });
  }
  return scriptPromise;
}

/**
 * Cloudflare Turnstile (playbook D10), loaded only when a site key is set.
 * Remount it (change ``key``) to get a fresh token after a refused start.
 */
export function Turnstile({ siteKey, onToken }: { siteKey: string; onToken: (token: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const handler = useRef(onToken);
  handler.current = onToken;

  useEffect(() => {
    let widget: string | null = null;
    let gone = false;
    loadScript()
      .then(() => {
        if (gone || !box.current || !window.turnstile) return;
        widget = window.turnstile.render(box.current, {
          sitekey: siteKey,
          theme: "light",
          size: "flexible",
          callback: (token: string) => handler.current(token),
          "expired-callback": () => handler.current(""),
          "error-callback": () => handler.current(""),
        });
      })
      .catch(() => handler.current(""));
    return () => {
      gone = true;
      if (widget && window.turnstile) window.turnstile.remove(widget);
    };
  }, [siteKey]);

  return <div ref={box} className="min-h-[65px]" />;
}
