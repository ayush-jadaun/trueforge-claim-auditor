import { useCallback, useEffect, useRef, useState } from "react";

/** Load once (and every `interval` ms if given). Keeps the last good data on a failed refresh. */
export function useLoad(fn, deps = [], { interval = 0, enabled = true } = {}) {
  const [state, setState] = useState({ data: undefined, error: null, loading: enabled });
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const alive = useRef(true);
  const seq = useRef(0);

  const reload = useCallback(async () => {
    const my = ++seq.current;
    try {
      const data = await fnRef.current();
      if (alive.current && my === seq.current) setState({ data, error: null, loading: false });
      return data;
    } catch (error) {
      if (alive.current && my === seq.current) setState((s) => ({ data: s.data, error, loading: false }));
      return undefined;
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    if (!enabled) return undefined;
    setState((s) => ({ ...s, loading: s.data === undefined }));
    const first = reload();
    let t = null;
    if (interval) {
      // the next poll is scheduled only after the previous one finished, so slow calls never pile up
      const loop = () => {
        t = setTimeout(async () => {
          if (document.visibilityState !== "hidden") await reload();
          if (alive.current) loop();
        }, interval);
      };
      first.then(() => alive.current && loop());
    }
    return () => {
      alive.current = false;
      clearTimeout(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, enabled, interval]);

  return { ...state, reload, setData: (data) => setState((s) => ({ ...s, data })) };
}

export function useDocumentTitle(title) {
  useEffect(() => {
    document.title = title ? `${title} · BimaAudit` : "BimaAudit";
  }, [title]);
}
