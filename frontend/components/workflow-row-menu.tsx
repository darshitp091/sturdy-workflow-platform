"use client";

import { createPortal } from "react-dom";
import { useEffect, useRef, useState } from "react";

type WorkflowRowMenuProps = { workflowName: string; onDelete: () => void };

export function WorkflowRowMenu({ workflowName, onDelete }: WorkflowRowMenuProps) {
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [position, setPosition] = useState<{ top: number; right: number } | null>(null);

  useEffect(() => {
    if (!position) return;
    function dismiss(event: Event) {
      const target = event.target as Node | null;
      if (target instanceof Element && target.closest("dialog[open]")) return;
      if (target && (triggerRef.current?.contains(target) || menuRef.current?.contains(target))) return;
      const restoreTrigger = (event.type === "scroll" || event.type === "resize") && Boolean(menuRef.current?.contains(document.activeElement));
      setPosition(null);
      if (restoreTrigger) window.requestAnimationFrame(() => triggerRef.current?.focus({ preventScroll: true }));
    }
    function onKeyDown(event: KeyboardEvent) {
      if (document.querySelector("dialog[open]")) return;
      if (event.key !== "Escape") return;
      event.preventDefault();
      setPosition(null);
      triggerRef.current?.focus();
    }
    document.addEventListener("pointerdown", dismiss, true);
    window.addEventListener("scroll", dismiss, true);
    window.addEventListener("resize", dismiss);
    document.addEventListener("keydown", onKeyDown);
    window.requestAnimationFrame(() => menuRef.current?.querySelector<HTMLButtonElement>("[role='menuitem']")?.focus());
    return () => {
      document.removeEventListener("pointerdown", dismiss, true);
      window.removeEventListener("scroll", dismiss, true);
      window.removeEventListener("resize", dismiss);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [position]);

  function openMenu() {
    const bounds = triggerRef.current?.getBoundingClientRect();
    if (!bounds) return;
    const menuHeight = 42;
    const top = bounds.bottom + menuHeight + 4 <= window.innerHeight
      ? bounds.bottom + 4
      : Math.max(8, bounds.top - menuHeight - 4);
    setPosition({ top, right: Math.max(8, window.innerWidth - bounds.right) });
  }

  return <>
    <button className="workflow-row-menu-trigger" ref={triggerRef} type="button" aria-label={`More actions for ${workflowName}`} aria-haspopup="menu" aria-expanded={Boolean(position)} onClick={() => position ? setPosition(null) : openMenu()}>⋯</button>
    {position && createPortal(<div className="workflow-floating-menu" ref={menuRef} role="menu" style={{ top: position.top, right: position.right }}>
      <button type="button" role="menuitem" onClick={onDelete}>Delete workflow</button>
    </div>, document.body)}
  </>;
}