import { useRef, useState, useCallback, useEffect } from 'react';

/**
 * VerticalSplit — a two-pane vertical split with a draggable divider between a
 * top pane (grows to fill) and a bottom pane (user-sized). Dragging the gutter
 * resizes the bottom pane; the top pane takes the remaining space. Used to let
 * the researcher trade space between the live map and the Timeline/Live section.
 *
 * The bottom height is clamped to [minBottom, container - minTop] so neither
 * pane can be dragged away entirely.
 */
export default function VerticalSplit({
  top,
  bottom,
  initialBottom = 220,
  minTop = 120,
  minBottom = 80,
}) {
  const containerRef = useRef(null);
  const [bottomHeight, setBottomHeight] = useState(initialBottom);
  const draggingRef = useRef(false);

  const clamp = useCallback(
    (h) => {
      const container = containerRef.current;
      const maxBottom = container
        ? container.clientHeight - minTop
        : Infinity;
      return Math.max(minBottom, Math.min(h, maxBottom));
    },
    [minTop, minBottom]
  );

  const onPointerMove = useCallback(
    (e) => {
      if (!draggingRef.current || !containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      // Bottom height = distance from the pointer to the container's bottom edge.
      setBottomHeight(clamp(rect.bottom - e.clientY));
    },
    [clamp]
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

  // Keep the bottom pane within bounds when the window/container resizes.
  useEffect(() => {
    const onResize = () => setBottomHeight((h) => clamp(h));
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, [clamp]);

  const startDragging = useCallback((e) => {
    e.preventDefault();
    draggingRef.current = true;
    document.body.style.cursor = 'row-resize';
    document.body.style.userSelect = 'none';
  }, []);

  return (
    <div className="vsplit" ref={containerRef}>
      <div className="vsplit-top">{top}</div>
      <div
        className="vsplit-gutter"
        onPointerDown={startDragging}
        role="separator"
        aria-orientation="horizontal"
        title="Drag to resize"
      >
        <span className="vsplit-grip" />
      </div>
      <div className="vsplit-bottom" style={{ height: bottomHeight }}>
        {bottom}
      </div>
    </div>
  );
}
