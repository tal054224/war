import { useRef, useState, useCallback, useEffect } from 'react';

/**
 * ResizablePanel — wraps a stacked cockpit panel (Agent Inspector, god-mode
 * panels) in a user-sized box with a *visible* bottom drag handle, matching the
 * map/live split's gutter so the resize affordance is discoverable (unlike the
 * native CSS corner grip). When the panel is collapsed the box shrinks to its
 * content and the handle is hidden.
 */
export default function ResizablePanel({
  children,
  collapsed = false,
  initialHeight = 260,
  minHeight = 96,
  maxHeight = 900,
}) {
  const [height, setHeight] = useState(initialHeight);
  const boxRef = useRef(null);
  const draggingRef = useRef(false);

  const onPointerMove = useCallback(
    (e) => {
      if (!draggingRef.current || !boxRef.current) return;
      const top = boxRef.current.getBoundingClientRect().top;
      const next = Math.max(minHeight, Math.min(e.clientY - top, maxHeight));
      setHeight(next);
    },
    [minHeight, maxHeight]
  );

  const stopDragging = useCallback(() => {
    draggingRef.current = false;
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
  }, []);

  useEffect(() => {
    window.addEventListener('pointermove', onPointerMove);
    window.addEventListener('pointerup', stopDragging);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', stopDragging);
    };
  }, [onPointerMove, stopDragging]);

  const startDragging = useCallback((e) => {
    e.preventDefault();
    draggingRef.current = true;
    document.body.style.cursor = 'row-resize';
    document.body.style.userSelect = 'none';
  }, []);

  return (
    <div
      className="resizable-panel"
      ref={boxRef}
      style={collapsed ? undefined : { height }}
    >
      <div className="resizable-panel-body">{children}</div>
      {!collapsed && (
        <div
          className="resizable-panel-gutter"
          onPointerDown={startDragging}
          role="separator"
          aria-orientation="horizontal"
          title="Drag to resize"
        >
          <span className="vsplit-grip" />
        </div>
      )}
    </div>
  );
}
