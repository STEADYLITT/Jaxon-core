// Switches the canvas between drawing every frame and drawing only on demand (ADR-120).
import { useThree } from "@react-three/fiber";
import { useEffect } from "react";

import { isIdle, lastTouch, onWake } from "../lib/idle";
import { useCity } from "../lib/store";

export function IdleGate() {
  const setFrameloop = useThree((s) => s.setFrameloop);
  const invalidate = useThree((s) => s.invalidate);
  useEffect(() => {
    let mode: "always" | "demand" = "always";
    const check = () => {
      const st = useCity.getState();
      const idle = isIdle({
        now: performance.now(), lastInput: lastTouch(), lastEvent: st.pulseAt,
        hidden: document.hidden, effects: st.active.length + st.queue.length,
        cameraBusy: !!(window as unknown as { __cityCamBusy?: boolean }).__cityCamBusy,
        replaying: !!st.replay?.playing, walking: st.walk,
      });
      const want = idle ? "demand" : "always";
      if (want !== mode) {
        mode = want;
        setFrameloop(want);
        document.documentElement.dataset.cityIdle = idle ? "1" : "0";
        if (!idle) invalidate();
      }
    };
    document.documentElement.dataset.cityIdle = "0";
    const t = window.setInterval(check, 1000);
    const off = onWake(check);
    const unsub = useCity.subscribe((st, prev) => {
      if (st.pulseAt !== prev.pulseAt || st.focus !== prev.focus || st.snapshot !== prev.snapshot
        || st.queue.length !== prev.queue.length) { check(); invalidate(); }
    });
    return () => { window.clearInterval(t); off(); unsub(); };
  }, [setFrameloop, invalidate]);
  return null;
}
