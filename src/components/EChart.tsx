"use client";

import { useEffect, useLayoutEffect, useRef } from "react";
import type { ECharts, EChartsCoreOption } from "echarts/core";

const FONT = '"Geist Variable", ui-sans-serif, system-ui, sans-serif';

function draw(c: ECharts, option: EChartsCoreOption) {
  c.setOption({ textStyle: { fontFamily: FONT }, ...option }, { notMerge: true });
}

type Props = {
  option: EChartsCoreOption;
  className?: string;
  onClick?: (params: { dataIndex: number; seriesIndex?: number; componentType?: string; name?: string }) => void;
  ariaLabel: string;
  /** Called with the category index under the pointer (axis tooltip charts), or null when it leaves. */
  onHoverIndex?: (index: number | null) => void;
};

/** Thin ECharts wrapper: one chart instance per element, resized with its container. */
export default function EChart({ option, className, onClick, ariaLabel, onHoverIndex }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<ECharts | null>(null);
  const clickRef = useRef(onClick);
  const hoverRef = useRef(onHoverIndex);
  useLayoutEffect(() => {
    clickRef.current = onClick;
    hoverRef.current = onHoverIndex;
  });

  const optionRef = useRef(option);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let cleanup: (() => void) | null = null;
    let gone = false;
    import("@/components/echarts-core")
      .then(({ init }) => {
        if (gone) return;
        const c = init(el, undefined, { renderer: "canvas" });
        chart.current = c;
        c.on("click", (p) => clickRef.current?.(p as { dataIndex: number }));
        c.on("updateAxisPointer", (e) => {
          const info = (e as { axesInfo?: { value: number }[] }).axesInfo?.[0];
          hoverRef.current?.(info ? Number(info.value) : null);
        });
        c.getZr().on("globalout", () => hoverRef.current?.(null));
        // touch: lifting the finger ends a scrub and returns to the latest value
        const release = () => {
          c.dispatchAction({ type: "hideTip" });
          c.dispatchAction({ type: "updateAxisPointer", currTrigger: "leave" });
          hoverRef.current?.(null);
        };
        el.addEventListener("touchend", release, { passive: true });
        el.addEventListener("touchcancel", release, { passive: true });
        const ro = new ResizeObserver(() => c.resize());
        ro.observe(el);
        cleanup = () => {
          ro.disconnect();
          el.removeEventListener("touchend", release);
          el.removeEventListener("touchcancel", release);
          c.dispose();
          chart.current = null;
        };
        draw(c, optionRef.current);
      })
      .catch((e) => console.error("chart failed to load", e));
    return () => {
      gone = true;
      cleanup?.();
    };
  }, []);

  useEffect(() => {
    optionRef.current = option; // drawn on load if the library is still downloading
    if (chart.current) draw(chart.current, option);
  }, [option]);

  return <div ref={ref} role="img" aria-label={ariaLabel} className={className} />;
}
